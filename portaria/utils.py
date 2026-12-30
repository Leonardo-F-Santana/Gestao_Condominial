import hashlib

import hmac

import json

import os

import re

import threading

import pywebpush

from pywebpush import WebPushException

from django.conf import settings

from django.core.exceptions import ObjectDoesNotExist, SuspiciousFileOperation

from django.core.signing import BadSignature, Signer, b64_decode, b64_encode

from django.db import close_old_connections, connection, transaction

from django.db.models import Count, F, Q

from django.urls import reverse

from django.utils import timezone

from django.utils._os import safe_join

from .models import AreaComum, Condominio, Morador, Pauta, PushSubscription, Reserva, Voto

def _is_subscription_gone(ex):

    if ex.response is not None:

        if ex.response.status_code in (410, 404, 401):

            return True

    msg = str(ex)

    if '410' in msg or 'Gone' in msg:

        return True

    return False


def _montar_payload_push(titulo, mensagem, link='/', icon=None, tag=None):

    dados = {
        'titulo': titulo,
        'mensagem': mensagem,
        'link': link or '/',
    }
    if icon:
        dados['icon'] = icon
    if tag:
        dados['tag'] = str(tag)
    return json.dumps(dados)


def _enviar_lote_push_worker(payload, inscricao_ids, em_thread=False):

    sucessos = 0
    falhas = 0
    ids_para_deletar = []

    try:

        inscricoes = list(
            PushSubscription.objects.filter(id__in=inscricao_ids).select_related('usuario')
        )

        for inscricao in inscricoes:

            username = getattr(inscricao.usuario, 'username', str(inscricao.usuario_id))

            try:

                pywebpush.webpush(

                    subscription_info={

                        "endpoint": inscricao.endpoint,

                        "keys": {

                            "p256dh": inscricao.p256dh,

                            "auth": inscricao.auth

                        }

                    },

                    data=payload,

                    vapid_private_key=settings.VAPID_PRIVATE_KEY,

                    vapid_claims={"sub": settings.VAPID_ADMIN_EMAIL},

                    timeout=5

                )

                sucessos += 1

                print(f"  [+] PUSH OK -> {username} (endpoint ...{inscricao.endpoint[-30:]})")

            except WebPushException as ex:

                falhas += 1

                if _is_subscription_gone(ex):

                    ids_para_deletar.append(inscricao.id)

                    print(f"  [x] EXPIRADA -> removendo inscrição de {username}")

                else:

                    print(f"  [-] ERRO PUSH -> {username}: {repr(ex)}")

            except Exception as ex:

                # Falhas transitórias de rede/timeout NÃO removem inscrições válidas
                falhas += 1

                print(f"  [-] ERRO TRANSITÓRIO PUSH ({type(ex).__name__}) -> {username}: {repr(ex)}")

        if ids_para_deletar:

            deletados = PushSubscription.objects.filter(id__in=ids_para_deletar).delete()[0]

            print(f"  [🧹] Limpeza: {deletados} inscrições expiradas removidas")

        print(f"  [📊] Push finalizado: {sucessos} sucesso(s), {falhas} falha(s), {len(ids_para_deletar)} removida(s)")

        return {
            'enviadas': sucessos,
            'falhas': falhas,
            'removidas': len(ids_para_deletar),
        }

    finally:

        if em_thread:

            close_old_connections()


def _usuario_pertence_condominio(usuario, condominio):

    if not usuario or not condominio:

        return False

    condominio_id = condominio.id if hasattr(condominio, 'id') else condominio

    if usuario.condominios.filter(id=condominio_id).exists():

        return True

    for perfil_attr in ('morador', 'sindico', 'porteiro_perfil', 'zelador_perfil'):

        try:

            perfil = getattr(usuario, perfil_attr, None)

        except (ObjectDoesNotExist, AttributeError):

            perfil = None

        if perfil and getattr(perfil, 'condominio_id', None) == condominio_id:

            return True

    return False


def _filtrar_usuario_ids_do_condominio(usuario_ids, condominio):
    """
    Valida pertencimento multi-tenant em lote (O(1) queries SQL),
    evitando consultas N+1 quando houver centenas/milhares de destinatários.
    """
    if not usuario_ids or not condominio:
        return set()

    condominio_id = condominio.id if hasattr(condominio, 'id') else condominio
    from django.contrib.auth import get_user_model
    from .models import Porteiro, Sindico, Zelador

    User = get_user_model()
    ids_unicos = set(usuario_ids)

    permitidos = set(
        User.objects.filter(id__in=ids_unicos, condominios__id=condominio_id)
        .values_list('id', flat=True)
    )
    restantes = ids_unicos - permitidos

    if restantes:
        permitidos.update(
            Morador.objects.filter(usuario_id__in=restantes, condominio_id=condominio_id)
            .values_list('usuario_id', flat=True)
        )
        restantes -= permitidos

    if restantes:
        permitidos.update(
            Sindico.objects.filter(usuario_id__in=restantes, condominio_id=condominio_id)
            .values_list('usuario_id', flat=True)
        )
        restantes -= permitidos

    if restantes:
        permitidos.update(
            Porteiro.objects.filter(usuario_id__in=restantes, condominio_id=condominio_id)
            .values_list('usuario_id', flat=True)
        )
        restantes -= permitidos

    if restantes:
        permitidos.update(
            Zelador.objects.filter(usuario_id__in=restantes, condominio_id=condominio_id)
            .values_list('usuario_id', flat=True)
        )

    return permitidos


def disparar_push_em_lote(usuarios, titulo, mensagem, link='/', condominio=None, icon=None, tag=None):
    """
    Envia notificações WebPush para múltiplos usuários elegíveis usando consultas
    agregadas (sem N+1) e no máximo 1 único worker/thread em background.
    """
    vapid_private_key = getattr(settings, 'VAPID_PRIVATE_KEY', None)
    vapid_admin_email = getattr(settings, 'VAPID_ADMIN_EMAIL', None)

    if not vapid_private_key or not vapid_admin_email:
        return

    elegiveis_ids = []
    vistos = set()
    for usuario in (usuarios or []):
        if not usuario or not getattr(usuario, 'id', None):
            continue
        if usuario.id in vistos:
            continue
        if not getattr(usuario, 'receber_push', False):
            continue
        vistos.add(usuario.id)
        elegiveis_ids.append(usuario.id)

    if not elegiveis_ids:
        return

    if condominio is not None:
        permitidos = _filtrar_usuario_ids_do_condominio(elegiveis_ids, condominio)
        elegiveis_ids = [uid for uid in elegiveis_ids if uid in permitidos]
        if not elegiveis_ids:
            return

    inscricao_ids = list(
        PushSubscription.objects.filter(usuario_id__in=elegiveis_ids).values_list('id', flat=True)
    )
    if not inscricao_ids:
        return

    payload = _montar_payload_push(titulo=titulo, mensagem=mensagem, link=link, icon=icon, tag=tag)

    if getattr(settings, 'WEBPUSH_ASYNC', True):
        t = threading.Thread(
            target=_enviar_lote_push_worker,
            args=(payload, inscricao_ids, True),
            daemon=True,
        )
        t.start()
    else:
        _enviar_lote_push_worker(payload, inscricao_ids, em_thread=False)


def disparar_push_individual(usuario, titulo, mensagem, link='/', condominio=None, icon=None, tag=None):

    vapid_private_key = getattr(settings, 'VAPID_PRIVATE_KEY', None)

    vapid_admin_email = getattr(settings, 'VAPID_ADMIN_EMAIL', None)

    if not vapid_private_key or not vapid_admin_email:

        return

    if not usuario or not getattr(usuario, 'receber_push', False):

        return

    if condominio is not None and not _usuario_pertence_condominio(usuario, condominio):

        return

    inscricao_ids = list(PushSubscription.objects.filter(usuario=usuario).values_list('id', flat=True))

    print(f"\n=== PUSH INDIVIDUAL -> {usuario.username} ({len(inscricao_ids)} inscrições) ===")

    if not inscricao_ids:

        print("  Nenhuma inscrição encontrada. Abortando.")

        print("==========================================\n")

        return

    payload = _montar_payload_push(titulo=titulo, mensagem=mensagem, link=link, icon=icon, tag=tag)

    if getattr(settings, 'WEBPUSH_ASYNC', True):

        t = threading.Thread(

            target=_enviar_lote_push_worker,

            args=(payload, inscricao_ids, True),

            daemon=True

        )

        t.start()

        print("  Thread de push disparada em background.")

    else:

        _enviar_lote_push_worker(payload, inscricao_ids, em_thread=False)

        print("  Push executado de forma síncrona.")

    print("==========================================\n")


def enviar_push_teste_usuario(usuario, endpoint=None, link='/'):
    """
    Executa envio síncrono de notificação de teste estritamente para inscrições
    pertencentes ao próprio `usuario` (opcionalmente filtradas por `endpoint`).
    """
    vapid_private_key = getattr(settings, 'VAPID_PRIVATE_KEY', None)
    vapid_admin_email = getattr(settings, 'VAPID_ADMIN_EMAIL', None)

    if not vapid_private_key or not vapid_admin_email:
        return {
            'ok': False,
            'status_code': 400,
            'enviadas': 0,
            'removidas': 0,
            'mensagem': 'Serviço de notificações Push não está configurado no servidor.',
        }

    qs = PushSubscription.objects.filter(usuario=usuario)
    if endpoint:
        qs = qs.filter(endpoint=endpoint)

    inscricao_ids = list(qs.values_list('id', flat=True))
    if not inscricao_ids:
        return {
            'ok': False,
            'status_code': 400,
            'enviadas': 0,
            'removidas': 0,
            'mensagem': 'Nenhuma inscrição de notificação ativa encontrada para este usuário/dispositivo.',
        }

    payload = _montar_payload_push(
        titulo='Notificação de Teste',
        mensagem='Suas notificações push estão funcionando corretamente neste dispositivo!',
        link=link,
        tag='push-teste',
    )
    resultado = _enviar_lote_push_worker(payload, inscricao_ids, em_thread=False)
    enviadas = resultado['enviadas']
    removidas = resultado['removidas']

    if enviadas > 0:
        return {
            'ok': True,
            'status_code': 200,
            'enviadas': enviadas,
            'removidas': removidas,
            'mensagem': 'Notificação de teste enviada com sucesso!',
        }

    return {
        'ok': False,
        'status_code': 502,
        'enviadas': 0,
        'removidas': removidas,
        'mensagem': 'Não foi possível entregar a notificação de teste. Reative as notificações neste dispositivo e tente novamente.',
    }


MIME_LOGO_CONDOMINIO = {
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.webp': 'image/webp',
}


def obter_caminho_logo_condominio(condominio):
    """
    Valida e resolve o caminho absoluto e o MIME type real da logo de um condomínio
    em MEDIA_ROOT usando safe_join + os.path.isfile, retornando (None, None) se
    ausente, inválida ou fora de MEDIA_ROOT.
    """
    if not condominio:
        return None, None
    logo = getattr(condominio, 'logo', None)
    logo_name = getattr(logo, 'name', '') if logo else ''
    if not logo_name:
        return None, None

    media_root = os.path.abspath(str(settings.MEDIA_ROOT))
    try:
        full_path = safe_join(media_root, logo_name)
    except (SuspiciousFileOperation, ValueError):
        return None, None

    if not os.path.isfile(full_path):
        return None, None

    ext = os.path.splitext(full_path)[1].lower()
    content_type = MIME_LOGO_CONDOMINIO.get(ext)
    if not content_type:
        return None, None

    return full_path, content_type


def condominio_logo_disponivel(condominio):
    """Retorna True somente se a logo do condomínio existir em disco com extensão suportada."""
    full_path, _ = obter_caminho_logo_condominio(condominio)
    return bool(full_path)


def obter_morador_aprovado(user):
    """
    Retorna o perfil Morador vinculado ao usuário somente quando autenticado,
    associado a um condomínio e com status_aprovacao == 'APROVADO'.
    """
    if not user or not getattr(user, 'is_authenticated', False):
        return None
    try:
        morador = user.morador
    except (ObjectDoesNotExist, AttributeError):
        return None
    if not morador or not getattr(morador, 'condominio_id', None):
        return None
    if getattr(morador, 'status_aprovacao', None) != 'APROVADO':
        return None
    return morador


def usuario_pode_usar_modo_morador(user):
    """
    Retorna True somente para síndicos (tipo_usuario == 'sindico') que possuam
    um perfil Morador aprovado vinculado à mesma conta.
    """
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    if getattr(user, 'tipo_usuario', '') != 'sindico':
        return False
    return obter_morador_aprovado(user) is not None


def usuario_pode_voltar_modo_sindico(user):
    """Retorna True somente para usuários com tipo_usuario == 'sindico'."""
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    return getattr(user, 'tipo_usuario', '') == 'sindico'


def obter_icone_push_condominio(condominio):
    """
    Retorna a URL pública da logo do condomínio para uso em notificações WebPush
    quando o condomínio possuir logo válida e codigo_convite; caso contrário retorna None
    (permitindo fallback seguro no Service Worker).
    """
    if not condominio:
        return None
    logo = getattr(condominio, 'logo', None)
    codigo_convite = getattr(condominio, 'codigo_convite', None)
    if not logo or not getattr(logo, 'name', '') or not codigo_convite:
        return None
    try:
        return reverse('logo_publica_condominio', kwargs={'codigo_convite': codigo_convite})
    except Exception:
        return None


def notificar_portaria_do_condominio(condominio, titulo, mensagem, link='/', tag=None, icon=None):
    """
    Localiza em consulta única os usuários ativos da portaria vinculados ao condomínio
    (com receber_push=True) e dispara notificação WebPush em lote com isolamento multi-tenant.
    """
    if not condominio:
        return

    from django.contrib.auth import get_user_model

    User = get_user_model()
    porteiros = list(
        User.objects.filter(
            Q(condominios=condominio) | Q(porteiro_perfil__condominio=condominio),
            tipo_usuario='porteiro',
            is_active=True,
            receber_push=True,
        ).distinct()
    )
    if not porteiros:
        return

    icone_final = icon or obter_icone_push_condominio(condominio)
    disparar_push_em_lote(
        usuarios=porteiros,
        titulo=titulo or 'Alerta da Portaria',
        mensagem=mensagem,
        link=link or '/',
        condominio=condominio,
        icon=icone_final,
        tag=tag,
    )


def resolver_condominio_ativo(request):
    if not request or not getattr(request, 'user', None) or not request.user.is_authenticated:
        return None

    user = request.user
    condominio_id = None
    session = getattr(request, 'session', None)
    if session is not None:
        raw_id = session.get('condominio_ativo_id')
        if raw_id is not None:
            try:
                condominio_id = int(raw_id)
            except (TypeError, ValueError):
                condominio_id = None

    def _get_perfil_condominio(attr_name):
        try:
            perfil = getattr(user, attr_name, None)
        except (ObjectDoesNotExist, AttributeError):
            perfil = None
        if perfil and getattr(perfil, 'condominio_id', None):
            return perfil.condominio
        return None

    if condominio_id:
        cond = user.condominios.filter(id=condominio_id).first()
        if cond:
            return cond

        for perfil_attr in ('sindico', 'porteiro_perfil', 'zelador_perfil', 'morador'):
            perfil_cond = _get_perfil_condominio(perfil_attr)
            if perfil_cond and perfil_cond.id == condominio_id:
                return perfil_cond

        if user.is_superuser:
            cond = Condominio.objects.filter(id=condominio_id).first()
            if cond:
                return cond

    cond = user.condominios.first()
    if cond:
        return cond

    ordem_perfis = {
        'sindico': ('sindico', 'porteiro_perfil', 'zelador_perfil', 'morador'),
        'porteiro': ('porteiro_perfil', 'sindico', 'zelador_perfil', 'morador'),
        'zelador': ('zelador_perfil', 'porteiro_perfil', 'sindico', 'morador'),
        'morador': ('morador', 'sindico', 'porteiro_perfil', 'zelador_perfil'),
    }.get(getattr(user, 'tipo_usuario', ''), ('sindico', 'porteiro_perfil', 'zelador_perfil', 'morador'))

    for perfil_attr in ordem_perfis:
        perfil_cond = _get_perfil_condominio(perfil_attr)
        if perfil_cond:
            return perfil_cond

    return None


CONVITE_RESERVA_SALT = 'portaria.convite_reserva.v1'


def gerar_token_convite_reserva(reserva_id):
    """
    Gera token assinado (anti-enumeração) para acesso público ao convite de reserva
    usando django.core.signing.Signer com salt específico e caracteres URL-safe.
    """
    payload = b64_encode(f"res:{int(reserva_id)}".encode('utf-8')).decode('ascii')
    signer = Signer(salt=CONVITE_RESERVA_SALT, sep='.')
    return signer.sign(payload)


def validar_token_convite_reserva(token):
    """
    Valida token assinado de convite de reserva e retorna o ID inteiro da reserva.
    Levanta BadSignature para tokens adulterados, inválidos ou IDs sequenciais.
    """
    if not token or not isinstance(token, str):
        raise BadSignature("Token ausente.")

    signer = Signer(salt=CONVITE_RESERVA_SALT, sep='.')
    payload_b64 = signer.unsign(token)
    try:
        raw = b64_decode(payload_b64.encode('ascii')).decode('utf-8')
    except Exception as exc:
        raise BadSignature("Payload de token inválido.") from exc

    if not raw.startswith('res:'):
        raise BadSignature("Prefixo de token inválido.")

    reserva_id_str = raw[4:]
    if not reserva_id_str.isdigit():
        raise BadSignature("Identificador de reserva inválido.")

    return int(reserva_id_str)


def normalizar_bloco(valor):
    """
    Normaliza identificadores de bloco para comparação consistente entre
    cadastro de morador, pauta e votos (remove espaços extras, ignora caixa,
    trata prefixo opcional 'Bloco'/'Bl.' e zeros à esquerda em blocos numéricos).
    """
    texto = re.sub(r'\s+', ' ', (valor or '').strip().upper())
    if not texto:
        return ''
    sem_prefixo = re.sub(r'^(?:BLOCO|BL\.?)\s*[-:]?\s*', '', texto).strip()
    if sem_prefixo:
        texto = sem_prefixo
    if texto.isdigit():
        texto = texto.lstrip('0') or '0'
    return texto


def normalizar_apartamento(valor):
    """Normaliza identificador de apartamento removendo espaços extras e ignorando caixa."""
    return re.sub(r'\s+', ' ', (valor or '').strip().upper())


def morador_elegivel_pauta(morador, pauta, autorizadas_ids=None):
    """
    Valida no backend se o morador está aprovado, pertence ao condomínio da pauta
    e atende rigorosamente à regra de abrangência (GERAL, BLOCO ou MANUAL).
    """
    if not morador or not pauta:
        return False

    if not getattr(morador, 'condominio_id', None) or morador.condominio_id != pauta.condominio_id:
        return False

    if getattr(morador, 'status_aprovacao', None) != 'APROVADO':
        return False

    abrangencia = getattr(pauta, 'abrangencia', None)
    if abrangencia == 'GERAL':
        return True

    if abrangencia == 'BLOCO':
        alvo_norm = normalizar_bloco(pauta.bloco_alvo)
        bloco_morador_norm = normalizar_bloco(morador.bloco)
        return bool(alvo_norm) and bloco_morador_norm == alvo_norm

    if abrangencia == 'MANUAL':
        if autorizadas_ids is not None:
            return pauta.id in autorizadas_ids
        return pauta.votos_autorizados.filter(
            id=morador.id,
            condominio_id=morador.condominio_id,
        ).exists()

    return False


PAUTA_STATUS_LABELS = {
    'AGENDADA': 'Agendada',
    'ATIVA': 'Ativa',
    'ENCERRADA': 'Encerrada',
}


def obter_status_pauta(pauta, agora=None):
    """
    Retorna o status real da pauta ('AGENDADA', 'ATIVA' ou 'ENCERRADA')
    com base em data_inicio, data_fim e timezone.now().
    """
    agora = agora or timezone.now()
    if agora < pauta.data_inicio:
        return 'AGENDADA'
    if agora >= pauta.data_fim:
        return 'ENCERRADA'
    return 'ATIVA'


def obter_pautas_elegiveis_morador(morador, prefetch_opcoes=False):
    """
    Fonte única da verdade para listar todas as pautas às quais um morador
    aprovado tem elegibilidade no seu condomínio, sem N+1 e usando
    estritamente `morador_elegivel_pauta`.
    """
    if (
        not morador
        or not getattr(morador, 'condominio_id', None)
        or getattr(morador, 'status_aprovacao', None) != 'APROVADO'
    ):
        return []

    pautas_qs = (
        Pauta.objects.filter(condominio_id=morador.condominio_id)
        .select_related('condominio')
        .order_by('-data_inicio')
    )
    if prefetch_opcoes:
        pautas_qs = pautas_qs.prefetch_related('opcoes')

    autorizadas_ids = set(
        Pauta.objects.filter(
            condominio_id=morador.condominio_id,
            abrangencia='MANUAL',
            votos_autorizados=morador,
        ).values_list('id', flat=True)
    )

    return [
        pauta
        for pauta in pautas_qs
        if morador_elegivel_pauta(morador, pauta, autorizadas_ids=autorizadas_ids)
    ]


def obter_votos_unidade_morador(morador, pautas, incluir_opcao_abertas=True):
    """
    Retorna `{pauta_id: voto}` da unidade física do morador nas `pautas`
    informadas, comparando `(normalizar_bloco, normalizar_apartamento)` em
    Python para suportar registros legados com espaços ou variações de bloco.
    Mantém sigilo absoluto usando `.only(...)` (sem `opcao_escolhida`) para
    todas as pautas secretas e sempre que `incluir_opcao_abertas=False`.
    """
    if not morador or not getattr(morador, 'condominio_id', None) or not pautas:
        return {}

    apto_norm = normalizar_apartamento(morador.apartamento)
    if not apto_norm:
        return {}
    bloco_norm = normalizar_bloco(morador.bloco)

    pautas_lista = list(pautas)
    votos_por_pauta = {}

    if incluir_opcao_abertas:
        pautas_abertas_ids = [p.id for p in pautas_lista if not p.voto_secreto]
        pautas_secretas_ids = [p.id for p in pautas_lista if p.voto_secreto]
    else:
        pautas_abertas_ids = []
        pautas_secretas_ids = [p.id for p in pautas_lista]

    if pautas_abertas_ids:
        votos_abertos = (
            Voto.objects.filter(
                pauta_id__in=pautas_abertas_ids,
                pauta__condominio_id=morador.condominio_id,
            )
            .select_related('opcao_escolhida')
        )
        for voto in votos_abertos:
            if (
                voto.pauta_id not in votos_por_pauta
                and normalizar_bloco(voto.bloco) == bloco_norm
                and normalizar_apartamento(voto.apartamento) == apto_norm
            ):
                votos_por_pauta[voto.pauta_id] = voto

    if pautas_secretas_ids:
        votos_secretos = (
            Voto.objects.filter(
                pauta_id__in=pautas_secretas_ids,
                pauta__condominio_id=morador.condominio_id,
            )
            .only('id', 'pauta_id', 'bloco', 'apartamento', 'data_voto')
        )
        for voto in votos_secretos:
            if (
                voto.pauta_id not in votos_por_pauta
                and normalizar_bloco(voto.bloco) == bloco_norm
                and normalizar_apartamento(voto.apartamento) == apto_norm
            ):
                votos_por_pauta[voto.pauta_id] = voto

    return votos_por_pauta


def obter_pautas_pendentes_morador(morador, agora=None):
    """
    Fonte única da verdade para obter as pautas ATIVAS elegíveis em que a
    unidade do morador ainda não registrou voto.
    """
    agora = agora or timezone.now()
    pautas_elegiveis = obter_pautas_elegiveis_morador(morador, prefetch_opcoes=False)
    pautas_ativas = [
        pauta
        for pauta in pautas_elegiveis
        if obter_status_pauta(pauta, agora=agora) == 'ATIVA'
    ]
    if not pautas_ativas:
        return []

    votos_unidade = obter_votos_unidade_morador(
        morador,
        pautas_ativas,
        incluir_opcao_abertas=False,
    )
    return [pauta for pauta in pautas_ativas if pauta.id not in votos_unidade]


def calcular_quorum_pauta(pauta):
    """
    Calcula o quórum por unidade física distinta (bloco, apartamento) normalizada
    para a pauta, considerando apenas moradores APROVADO do mesmo condomínio
    e respeitando a abrangência (GERAL, BLOCO ou MANUAL).
    """
    qs = Morador.objects.filter(
        condominio_id=pauta.condominio_id,
        status_aprovacao='APROVADO',
    )

    abrangencia = getattr(pauta, 'abrangencia', 'GERAL')
    if abrangencia == 'GERAL':
        linhas_elegiveis = qs.values_list('bloco', 'apartamento')
    elif abrangencia == 'BLOCO':
        alvo_norm = normalizar_bloco(pauta.bloco_alvo)
        if not alvo_norm:
            linhas_elegiveis = []
        else:
            linhas_elegiveis = [
                (bloco, apartamento)
                for bloco, apartamento in qs.values_list('bloco', 'apartamento')
                if normalizar_bloco(bloco) == alvo_norm
            ]
    elif abrangencia == 'MANUAL':
        autorizados_ids = pauta.votos_autorizados.filter(
            condominio_id=pauta.condominio_id,
        ).values_list('id', flat=True)
        linhas_elegiveis = qs.filter(id__in=autorizados_ids).values_list('bloco', 'apartamento')
    else:
        linhas_elegiveis = []

    unidades_elegiveis = {
        (normalizar_bloco(bloco), normalizar_apartamento(apartamento))
        for bloco, apartamento in linhas_elegiveis
        if normalizar_apartamento(apartamento)
    }
    total_elegiveis = len(unidades_elegiveis)
    total_votantes = pauta.votos.count()

    if total_elegiveis > 0:
        percentual = round((total_votantes / total_elegiveis) * 100.0, 1)
    else:
        percentual = 0.0

    return {
        'total_elegiveis': total_elegiveis,
        'total_votantes': total_votantes,
        'percentual': percentual,
        'percentual_barra': min(percentual, 100.0),
    }


def _partes_naturais(texto):
    limpo = (texto or '').strip().upper()
    if not limpo:
        return ()
    return tuple(
        (0, int(parte)) if parte.isdigit() else (1, parte)
        for parte in re.split(r'(\d+)', limpo)
        if parte
    )


def chave_ordenacao_unidade(bloco, apartamento):
    """
    Chave de ordenação natural por (bloco, apartamento), tratando números
    ('2' < '10' < '101'), sufixos alfanuméricos ('101A') e bloco vazio.
    """
    return (_partes_naturais(bloco), _partes_naturais(apartamento))


def montar_resumo_apuracao_pauta(pauta, agora=None):
    """
    Monta o resumo consolidado da apuração de uma pauta reutilizando
    obter_status_pauta e calcular_quorum_pauta, cobrindo vencedora única,
    empate e ausência de votos sem divisão por zero.
    """
    status = obter_status_pauta(pauta, agora=agora)
    quorum = calcular_quorum_pauta(pauta)
    abstencoes = max(0, quorum['total_elegiveis'] - quorum['total_votantes'])

    opcoes_qs = pauta.opcoes.annotate(total_votos=Count('votos')).order_by('-total_votos', 'id')
    opcoes_lista = list(opcoes_qs)
    total_votantes = quorum['total_votantes']
    max_votos = max((op.total_votos for op in opcoes_lista), default=0)

    opcoes_apuradas = []
    opcoes_vencedoras = []

    for op in opcoes_lista:
        votos_op = op.total_votos
        percentual_op = round((votos_op / total_votantes) * 100.0, 1) if total_votantes > 0 else 0.0
        eh_lider = max_votos > 0 and votos_op == max_votos
        item = {
            'id': op.id,
            'texto': op.texto,
            'votos': votos_op,
            'percentual': percentual_op,
            'percentual_barra': min(percentual_op, 100.0),
            'eh_lider': eh_lider,
        }
        opcoes_apuradas.append(item)
        if eh_lider:
            opcoes_vencedoras.append(item)

    if total_votantes == 0 or max_votos == 0:
        resultado_tipo = 'SEM_VOTOS'
    elif len(opcoes_vencedoras) == 1:
        resultado_tipo = 'VENCEDORA_UNICA'
    else:
        resultado_tipo = 'EMPATE'

    return {
        'status': status,
        'status_label': PAUTA_STATUS_LABELS.get(status, status),
        'quorum': quorum,
        'abstencoes': abstencoes,
        'opcoes_apuradas': opcoes_apuradas,
        'resultado_tipo': resultado_tipo,
        'opcoes_vencedoras': opcoes_vencedoras,
    }


def gerar_codigo_autenticidade_ata(pauta, quorum, opcoes_apuradas, status=None):
    """
    Gera código determinístico HMAC-SHA256 usando settings.SECRET_KEY a partir
    dos dados estruturais da pauta, status e apuração (sem coluna adicional no banco).
    """
    status_efetivo = status or obter_status_pauta(pauta)
    payload = {
        'pauta_id': pauta.id,
        'condominio_id': pauta.condominio_id,
        'titulo': pauta.titulo,
        'data_inicio': pauta.data_inicio.isoformat() if pauta.data_inicio else '',
        'data_fim': pauta.data_fim.isoformat() if pauta.data_fim else '',
        'voto_secreto': bool(pauta.voto_secreto),
        'abrangencia': pauta.abrangencia,
        'bloco_alvo': (pauta.bloco_alvo or '').strip(),
        'status': status_efetivo,
        'total_elegiveis': int(quorum.get('total_elegiveis', 0)),
        'total_votantes': int(quorum.get('total_votantes', 0)),
        'opcoes': [
            [int(op.get('id', 0)), str(op.get('texto', '')), int(op.get('votos', 0))]
            for op in sorted(opcoes_apuradas, key=lambda o: int(o.get('id', 0)))
        ],
    }
    mensagem = json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    chave = str(settings.SECRET_KEY).encode('utf-8')
    digest_hex = hmac.new(chave, mensagem, hashlib.sha256).hexdigest()[:16].upper()
    blocos = '-'.join(digest_hex[i:i + 4] for i in range(0, 16, 4))
    return f"ATA-{pauta.id}-{blocos}"


def gerar_protocolo_voto(voto, pauta=None):
    """
    Gera protocolo determinístico HMAC-SHA256 usando settings.SECRET_KEY a partir
    dos dados estruturais do registro de voto (sem coluna adicional no banco).
    Aceita `pauta` já carregada em memória para evitar consultas N+1 quando
    `voto` é carregado com `.only(...)` em pautas secretas.
    """
    pauta_ref = pauta or voto.pauta
    payload = {
        'tipo': 'PROTOCOLO_VOTO',
        'voto_id': int(voto.id),
        'pauta_id': int(pauta_ref.id),
        'condominio_id': int(pauta_ref.condominio_id),
        'bloco': (voto.bloco or '').strip().upper(),
        'apartamento': (voto.apartamento or '').strip().upper(),
        'data_voto': voto.data_voto.isoformat() if voto.data_voto else '',
        'voto_secreto': bool(pauta_ref.voto_secreto),
    }
    mensagem = json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    chave = str(settings.SECRET_KEY).encode('utf-8')
    digest_hex = hmac.new(chave, mensagem, hashlib.sha256).hexdigest()[:12].upper()
    blocos = '-'.join(digest_hex[i:i + 4] for i in range(0, 12, 4))
    return f"VOTO-{pauta_ref.id}-{blocos}"


def criar_reserva_area_comum(
    *,
    area_id,
    morador,
    data,
    horario_inicio=None,
    horario_fim=None,
    observacoes='',
    lista_convidados='',
):
    """
    Cria uma reserva de área comum de forma atômica e livre de race condition
    serializando pela linha pai AreaComum (compatível com PostgreSQL e SQLite).
    Reservas com status CANCELADA ou RECUSADA não bloqueiam a data.
    Retorna (reserva, True) se criada ou (None, False) em caso de conflito.
    """
    with transaction.atomic():
        if connection.vendor == 'sqlite':
            AreaComum.objects.filter(
                id=area_id,
                condominio_id=morador.condominio_id,
                ativo=True,
            ).update(id=F('id'))

        area_locked = AreaComum.objects.select_for_update().get(
            id=area_id,
            condominio_id=morador.condominio_id,
            ativo=True,
        )

        conflito = Reserva.objects.filter(
            area=area_locked,
            data=data,
            status__in=['PENDENTE', 'APROVADA'],
        ).exists()

        if conflito:
            return None, False

        reserva = Reserva.objects.create(
            area=area_locked,
            morador=morador,
            data=data,
            horario_inicio=horario_inicio or area_locked.horario_abertura,
            horario_fim=horario_fim or area_locked.horario_fechamento,
            observacoes=observacoes,
            lista_convidados=lista_convidados,
            status='PENDENTE',
        )
        return reserva, True
