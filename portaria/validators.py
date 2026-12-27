import io
import os
import re
from PIL import Image, UnidentifiedImageError
from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _


BLOCKED_UPLOAD_EXTENSIONS = {
    '.html', '.htm', '.xhtml', '.shtml', '.svg', '.svgz', '.xml', '.xsl',
    '.js', '.mjs', '.cjs', '.jsx', '.ts', '.tsx',
    '.php', '.phtml', '.php3', '.php4', '.php5', '.phar',
    '.py', '.pyc', '.pyo', '.rb', '.pl', '.cgi',
    '.sh', '.bash', '.zsh', '.bat', '.cmd', '.ps1', '.psm1', '.vbs', '.vbe', '.wsf',
    '.exe', '.dll', '.msi', '.msp', '.com', '.scr', '.pif', '.hta',
    '.jar', '.war', '.ear', '.jsp', '.jspx', '.asp', '.aspx', '.ashx',
    '.swf', '.htaccess', '.htpasswd', '.ini', '.env', '.sql', '.sqlite', '.sqlite3',
}

ALLOWED_IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp'}
ALLOWED_DOCUMENT_EXTENSIONS = {'.pdf', '.jpg', '.jpeg', '.png', '.webp'}
ALLOWED_SPREADSHEET_EXTENSIONS = {'.xlsx', '.xls', '.csv'}


def _validar_nome_e_tamanho(arquivo, extensoes_permitidas, max_mb=5):
    if not arquivo:
        return None, None

    nome_original = str(getattr(arquivo, 'name', '') or '').strip()
    if not nome_original or '\x00' in nome_original:
        raise ValidationError("Nome de arquivo inválido.")

    nome_base = os.path.basename(nome_original)
    _, ext = os.path.splitext(nome_base)
    ext = ext.lower()

    if not ext:
        raise ValidationError("O arquivo enviado precisa possuir uma extensão válida.")

    if ext in BLOCKED_UPLOAD_EXTENSIONS:
        raise ValidationError(
            f"O envio de arquivos '{ext}' não é permitido por motivos de segurança."
        )

    # Verifica também extensões perigosas em nomes compostos (ex.: arquivo.php.jpg ou malicioso.html.pdf)
    partes = nome_base.lower().split('.')
    if len(partes) > 2:
        for parte in partes[1:-1]:
            if f'.{parte}' in BLOCKED_UPLOAD_EXTENSIONS:
                raise ValidationError(
                    "Nome de arquivo com extensão composta não permitida por motivos de segurança."
                )

    if ext not in extensoes_permitidas:
        permitidas_fmt = ", ".join(sorted(extensoes_permitidas))
        raise ValidationError(
            f"Formato de arquivo não permitido ({ext}). Formatos aceitos: {permitidas_fmt}."
        )

    max_bytes = int(max_mb * 1024 * 1024)
    tamanho = getattr(arquivo, 'size', None)
    if tamanho is not None and tamanho > max_bytes:
        raise ValidationError(f"O arquivo excede o tamanho máximo permitido de {max_mb}MB.")
    if tamanho is not None and tamanho == 0:
        raise ValidationError("O arquivo enviado está vazio.")

    return nome_base, ext


def _verificar_magic_bytes_imagem(raw_bytes, ext):
    if ext in {'.jpg', '.jpeg'}:
        return raw_bytes.startswith(b'\xff\xd8\xff')
    if ext == '.png':
        return raw_bytes.startswith(b'\x89PNG\r\n\x1a\n')
    if ext == '.webp':
        return len(raw_bytes) >= 12 and raw_bytes[:4] == b'RIFF' and raw_bytes[8:12] == b'WEBP'
    return False


def validar_upload_imagem(arquivo, max_mb=5):
    """
    Valida uploads de imagens permitidas (.jpg, .jpeg, .png, .webp)
    checando extensão, tamanho, magic bytes e integridade via Pillow em BytesIO.
    """
    if not arquivo:
        return arquivo

    _, ext = _validar_nome_e_tamanho(arquivo, ALLOWED_IMAGE_EXTENSIONS, max_mb=max_mb)

    try:
        arquivo.seek(0)
        conteudo = arquivo.read()
    finally:
        try:
            arquivo.seek(0)
        except Exception:
            pass

    if not conteudo:
        raise ValidationError("A imagem enviada está vazia.")

    if len(conteudo) > int(max_mb * 1024 * 1024):
        raise ValidationError(f"A imagem excede o tamanho máximo permitido de {max_mb}MB.")

    if not _verificar_magic_bytes_imagem(conteudo[:16], ext):
        raise ValidationError(
            "O conteúdo do arquivo não corresponde a uma imagem válida para a extensão informada."
        )

    buf = io.BytesIO(conteudo)
    try:
        with Image.open(buf) as img:
            formato = (img.format or '').upper()
            img.verify()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        raise ValidationError("Arquivo de imagem corrompido ou inválido.")

    ext_formato_esperado = {
        '.jpg': 'JPEG',
        '.jpeg': 'JPEG',
        '.png': 'PNG',
        '.webp': 'WEBP',
    }
    if formato != ext_formato_esperado.get(ext):
        raise ValidationError(
            "O formato real da imagem não corresponde à extensão do arquivo enviado."
        )

    try:
        arquivo.seek(0)
    except Exception:
        pass

    return arquivo


def validar_upload_documento(arquivo, max_mb=5):
    """
    Valida documentos/anexos permitidos (.pdf, .jpg, .jpeg, .png, .webp).
    Para PDF valida tamanho, extensão .pdf e assinatura %PDF- no início do arquivo,
    preservando metadados XML/XMP legítimos (ex.: boletos bancários).
    """
    if not arquivo:
        return arquivo

    _, ext = _validar_nome_e_tamanho(arquivo, ALLOWED_DOCUMENT_EXTENSIONS, max_mb=max_mb)

    if ext in ALLOWED_IMAGE_EXTENSIONS:
        return validar_upload_imagem(arquivo, max_mb=max_mb)

    # Validação de PDF
    try:
        arquivo.seek(0)
        cabecalho = arquivo.read(1024)
    finally:
        try:
            arquivo.seek(0)
        except Exception:
            pass

    if not cabecalho:
        raise ValidationError("O arquivo PDF enviado está vazio.")

    cabecalho_limpo = cabecalho.lstrip(b'\xef\xbb\xbf \t\r\n')
    if not cabecalho_limpo.startswith(b'%PDF-'):
        raise ValidationError("O arquivo enviado não possui assinatura válida de documento PDF.")

    return arquivo


def validar_upload_planilha(arquivo, max_mb=5):
    """
    Valida planilhas para importação em lote (.xlsx, .xls, .csv),
    bloqueando extensões perigosas e validando assinatura básica.
    """
    if not arquivo:
        return arquivo

    _, ext = _validar_nome_e_tamanho(arquivo, ALLOWED_SPREADSHEET_EXTENSIONS, max_mb=max_mb)

    try:
        arquivo.seek(0)
        amostra = arquivo.read(4096)
    finally:
        try:
            arquivo.seek(0)
        except Exception:
            pass

    if not amostra:
        raise ValidationError("A planilha enviada está vazia.")

    if ext == '.xlsx':
        if not amostra.startswith((b'PK\x03\x04', b'PK\x05\x06', b'PK\x07\x08')):
            raise ValidationError("O arquivo .xlsx enviado não possui assinatura válida.")
    elif ext == '.xls':
        if not amostra.startswith(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'):
            raise ValidationError("O arquivo .xls enviado não possui assinatura válida.")
    elif ext == '.csv':
        if b'\x00' in amostra:
            raise ValidationError("O arquivo .csv enviado contém dados binários inválidos.")
        try:
            texto_inicio = amostra.decode('utf-8-sig')
        except UnicodeDecodeError:
            try:
                texto_inicio = amostra.decode('latin-1')
            except UnicodeDecodeError:
                raise ValidationError("Não foi possível decodificar o arquivo .csv enviado.")
        inicio_lower = texto_inicio.lstrip().lower()
        if inicio_lower.startswith(('<!doctype html', '<html', '<script', '<svg', '<?xml', '<?php')):
            raise ValidationError("Conteúdo não permitido detectado no arquivo .csv.")

    return arquivo


class ComplexPasswordValidator:
    """
    Validate whether the password contains at least one uppercase letter,
    one lowercase letter, and one special character.
    """
    def validate(self, password, user=None):
        if not re.findall(r'[A-Z]', password):
            raise ValidationError(
                _("A senha deve conter pelo menos uma letra maiúscula."),
                code='password_no_upper',
            )
        if not re.findall(r'[a-z]', password):
            raise ValidationError(
                _("A senha deve conter pelo menos uma letra minúscula."),
                code='password_no_lower',
            )
        if not re.findall(r'[^a-zA-Z0-9]', password):
            raise ValidationError(
                _("A senha deve conter pelo menos um caractere especial."),
                code='password_no_symbol',
            )

    def get_help_text(self):
        return _(
            "Sua senha deve conter pelo menos uma letra maiúscula, "
            "uma letra minúscula e um caractere especial."
        )
