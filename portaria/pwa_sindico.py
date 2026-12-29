import io
import os
import uuid
from PIL import Image, ImageDraw, ImageOps
from django.core.files.base import ContentFile
from django.db.models.fields.files import FieldFile
from django.templatetags.static import static
from django.urls import reverse
from .validators import validar_upload_imagem


PWA_SINDICO_DEFAULT_SHORT_NAME = "KS Gestão"
PWA_SINDICO_DEFAULT_NAME = "KS Gestão — Painel do Síndico"
PWA_SINDICO_THEME_COLOR = "#343C49"
PWA_SINDICO_BG_COLOR = "#434C5B"
PWA_SINDICO_ICON_BG_RGB = (248, 250, 252)  # #F8FAFC (opaco p/ iOS e contraste de logos escuras)
PWA_SINDICO_SIZES = (180, 192, 512)
PWA_SINDICO_SAFE_RATIO = 0.72  # ~14% de margem segura em cada lado
PWA_SINDICO_LOGO_MAX_MB = 2

PWA_SINDICO_DEFAULT_STATIC_PATHS = {
    180: "img/pwa/sindico-default-180.png",
    192: "img/pwa/sindico-default-192.png",
    512: "img/pwa/sindico-default-512.png",
}


def validar_logo_pwa_sindico(arquivo):
    """
    Valida logotipo personalizado do PWA do síndico:
    exclusivamente PNG, JPG/JPEG ou WebP com tamanho máximo de 2 MB.
    Bloqueia SVG e demais formatos inseguros.
    """
    if not arquivo:
        return arquivo
    if isinstance(arquivo, FieldFile) and getattr(arquivo, "_committed", False):
        return arquivo
    return validar_upload_imagem(arquivo, max_mb=PWA_SINDICO_LOGO_MAX_MB)


def upload_pwa_logo_sindico(instance, filename):
    """
    Define caminho único para a logo original do PWA do síndico, permitindo
    remover a versão anterior somente após o processamento bem-sucedido da nova.
    """
    _, ext = os.path.splitext(os.path.basename(str(filename or "")))
    ext = ext.lower()
    if ext not in {".png", ".jpg", ".jpeg", ".webp"}:
        ext = ".png"
    token = getattr(instance, "pwa_token", None) or uuid.uuid4()
    sufixo = uuid.uuid4().hex[:8]
    return f"pwa_sindicos/originais/{token}_{sufixo}{ext}"


def caminho_relativo_icone_pwa(pwa_token, tamanho):
    return f"pwa_sindicos/{pwa_token}/icon-{int(tamanho)}.png"


def remover_arquivo_storage_seguro(storage, rel_path):
    if not storage or not rel_path:
        return
    try:
        if storage.exists(rel_path):
            storage.delete(rel_path)
    except OSError:
        pass


def remover_icones_gerados_pwa(storage, pwa_token):
    if not storage or not pwa_token:
        return
    for size in PWA_SINDICO_SIZES:
        remover_arquivo_storage_seguro(storage, caminho_relativo_icone_pwa(pwa_token, size))


def remover_arquivos_pwa_sindico(storage, pwa_token, old_logo_name=None):
    remover_arquivo_storage_seguro(storage, old_logo_name)
    remover_icones_gerados_pwa(storage, pwa_token)


def gerar_icones_pwa_sindico(usuario):
    """
    Processa `usuario.pwa_logo` uma única vez com Pillow gerando 3 PNGs quadrados
    otimizados (180x180, 192x192 e 512x512) centralizados com margem segura (~14%)
    sobre fundo opaco suave `#F8FAFC`.
    """
    if not usuario or not usuario.pwa_logo or not usuario.pwa_logo.name or not usuario.pwa_token:
        return []

    storage = usuario.pwa_logo.storage
    with storage.open(usuario.pwa_logo.name, "rb") as arquivo_original:
        raw_bytes = arquivo_original.read()

    buffers = {}
    with Image.open(io.BytesIO(raw_bytes)) as img_raw:
        img_oriented = ImageOps.exif_transpose(img_raw)
        img_rgba = img_oriented.convert("RGBA")
        orig_w, orig_h = img_rgba.size
        if orig_w <= 0 or orig_h <= 0:
            raise ValueError("Dimensões inválidas na imagem da logo do PWA.")

        for size in PWA_SINDICO_SIZES:
            inner = max(1, round(size * PWA_SINDICO_SAFE_RATIO))
            escala = min(inner / orig_w, inner / orig_h)
            novo_w = max(1, round(orig_w * escala))
            novo_h = max(1, round(orig_h * escala))

            resized = img_rgba.resize((novo_w, novo_h), Image.Resampling.LANCZOS)
            canvas = Image.new("RGBA", (size, size), (*PWA_SINDICO_ICON_BG_RGB, 255))
            pos_x = (size - novo_w) // 2
            pos_y = (size - novo_h) // 2
            canvas.paste(resized, (pos_x, pos_y), resized)

            out_buf = io.BytesIO()
            canvas.convert("RGB").save(out_buf, format="PNG", optimize=True)
            buffers[size] = out_buf.getvalue()

    gerados = []
    for size, png_bytes in buffers.items():
        rel_path = caminho_relativo_icone_pwa(usuario.pwa_token, size)
        remover_arquivo_storage_seguro(storage, rel_path)
        storage.save(rel_path, ContentFile(png_bytes))
        gerados.append(rel_path)

    return gerados


def usuario_eh_sindico_pwa(usuario):
    if not usuario or not getattr(usuario, "is_active", False):
        return False
    if getattr(usuario, "tipo_usuario", "") == "sindico":
        return True
    try:
        return bool(getattr(usuario, "sindico", None))
    except Exception:
        return False


def construir_branding_pwa_sindico(usuario):
    nome_custom = (getattr(usuario, "pwa_nome", None) or "").strip()
    short_name = nome_custom if nome_custom else PWA_SINDICO_DEFAULT_SHORT_NAME
    full_name = (
        f"{nome_custom} — Painel do Síndico"
        if nome_custom
        else PWA_SINDICO_DEFAULT_NAME
    )

    updated_at = getattr(usuario, "pwa_updated_at", None)
    version = str(int(updated_at.timestamp() * 1_000_000)) if updated_at else "1"

    logo_field = getattr(usuario, "pwa_logo", None)
    has_custom_logo = bool(logo_field and getattr(logo_field, "name", ""))

    token = getattr(usuario, "pwa_token", None)
    manifest_url = reverse("manifest_sindico", kwargs={"token": token})

    if has_custom_logo:
        icon_180_url = (
            f"{reverse('icone_pwa_sindico', kwargs={'token': token, 'tamanho': 180})}?v={version}"
        )
        icon_192_url = (
            f"{reverse('icone_pwa_sindico', kwargs={'token': token, 'tamanho': 192})}?v={version}"
        )
        icon_512_url = (
            f"{reverse('icone_pwa_sindico', kwargs={'token': token, 'tamanho': 512})}?v={version}"
        )
    else:
        icon_180_url = static(PWA_SINDICO_DEFAULT_STATIC_PATHS[180])
        icon_192_url = static(PWA_SINDICO_DEFAULT_STATIC_PATHS[192])
        icon_512_url = static(PWA_SINDICO_DEFAULT_STATIC_PATHS[512])

    return {
        "short_name": short_name,
        "name": full_name,
        "apple_title": short_name,
        "has_custom_logo": has_custom_logo,
        "version": version,
        "manifest_url": manifest_url,
        "icon_180_url": icon_180_url,
        "icon_192_url": icon_192_url,
        "icon_512_url": icon_512_url,
        "theme_color": PWA_SINDICO_THEME_COLOR,
        "background_color": PWA_SINDICO_BG_COLOR,
    }


def gerar_icones_padrao_estaticos(destino_dir):
    """
    Gera os 3 PNGs opacos estáticos de fallback do PWA do Síndico (180, 192, 512)
    na estética Titânio Intermediário (#343C49), com símbolo geométrico arquitetônico
    centralizado dentro da zona segura (~62%) em #F8FAFC e acento #60A5FA.
    """
    os.makedirs(destino_dir, exist_ok=True)

    base = 2048  # Supersampling 4x para anti-aliasing nítido
    bg_color = (52, 60, 73)          # #343C49
    ring_color = (74, 86, 104)       # contorno sutil interno
    white = (248, 250, 252)          # #F8FAFC
    white_soft = (208, 216, 228)     # #D0D8E4
    accent = (96, 165, 250)          # #60A5FA

    canvas = Image.new("RGB", (base, base), bg_color)
    draw = ImageDraw.Draw(canvas)

    # Moldura geométrica sutil dentro da zona segura (~62% = ~1270px centrado -> 389..1659)
    pad = 400
    draw.rounded_rectangle(
        [pad, pad, base - pad, base - pad],
        radius=220,
        fill=(62, 72, 88),
        outline=ring_color,
        width=18,
    )

    # Torre principal (esquerda-centro) em #F8FAFC
    draw.rounded_rectangle([610, 620, 1020, 1410], radius=44, fill=white)

    # Janelas minimalistas recortadas na cor da superfície (grade 2x4)
    for row in range(4):
        wy1 = 710 + row * 150
        wy2 = wy1 + 78
        draw.rounded_rectangle([690, wy1, 782, wy2], radius=16, fill=bg_color)
        draw.rounded_rectangle([848, wy1, 940, wy2], radius=16, fill=bg_color)

    # Torre executiva secundária (direita) com topo em declive geométrico suave
    draw.rounded_rectangle([1085, 810, 1438, 1410], radius=44, fill=white_soft)
    for row in range(3):
        wy1 = 895 + row * 145
        wy2 = wy1 + 72
        draw.rounded_rectangle([1165, wy1, 1358, wy2], radius=16, fill=bg_color)

    # Barra de acento estrutural na base em #60A5FA (identidade KS Tech)
    draw.rounded_rectangle([555, 1445, 1493, 1515], radius=35, fill=accent)

    # Coroa geométrica discreta em #60A5FA acima da torre principal
    draw.rounded_rectangle([735, 535, 895, 585], radius=24, fill=accent)

    caminhos = []
    for size in PWA_SINDICO_SIZES:
        resized = canvas.resize((size, size), Image.Resampling.LANCZOS)
        out_path = os.path.join(destino_dir, f"sindico-default-{size}.png")
        resized.save(out_path, format="PNG", optimize=True)
        caminhos.append(out_path)

    return caminhos
