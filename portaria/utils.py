import hashlib

import hmac

import json

import re

import threading

import pywebpush

from pywebpush import WebPushException

from django.conf import settings

from django.core.exceptions import ObjectDoesNotExist

from django.core.signing import BadSignature, Signer, b64_decode, b64_encode

from django.db import close_old_connections, connection, transaction

from django.db.models import Count, F

from django.utils import timezone

from .models import AreaComum, Condominio, Morador, PushSubscription, Reserva

def _is_subscription_gone(ex):

    pass

    if ex.response is not None:

        if ex.response.status_code in (410, 404, 401):

            return True

    msg = str(ex)

    if '410' in msg or 'Gone' in msg:

        return True

    return False

def _enviar_push_thread(usuario_id, payload, inscricao_ids, em_thread=False):

    from django.contrib.auth import get_user_model

    User = get_user_model()

    try:

        try:

            usuario = User.objects.get(id=usuario_id)

        except User.DoesNotExist:

            return

        inscricoes = PushSubscription.objects.filter(id__in=inscricao_ids)

        ids_para_deletar = []

        sucessos = 0

        for inscricao in inscricoes:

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

                print(f"  [+] PUSH OK -> {usuario.username} (endpoint ...{inscricao.endpoint[-30:]})")

            except WebPushException as ex:

                if _is_subscription_gone(ex):

                    ids_para_deletar.append(inscricao.id)

                    print(f"  [x] EXPIRADA -> removendo inscrição de {usuario.username}")

                else:

                    print(f"  [-] ERRO PUSH -> {usuario.username}: {repr(ex)}")

            except Exception as ex:

                error_name = type(ex).__name__

                if 'Timeout' in error_name or 'ConnectionError' in error_name:

                    ids_para_deletar.append(inscricao.id)

                    print(f"  [x] TIMEOUT/CONEXAO -> removendo inscrição de {usuario.username}")

                else:

                    print(f"  [-] ERRO GENÉRICO -> {usuario.username}: {repr(ex)}")

        if ids_para_deletar:

            deletados = PushSubscription.objects.filter(id__in=ids_para_deletar).delete()[0]

            print(f"  [🧹] Limpeza: {deletados} inscrições expiradas removidas para {usuario.username}")

        print(f"  [📊] Push finalizado: {sucessos} sucesso(s), {len(ids_para_deletar)} removida(s)")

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


def enviar_push_notification(usuario, title, body, icon='/static/img/icon-192.png', url='/', condominio=None):

    vapid_private_key = getattr(settings, 'VAPID_PRIVATE_KEY', None)

    vapid_admin_email = getattr(settings, 'VAPID_ADMIN_EMAIL', None)

    if not vapid_private_key or not vapid_admin_email:

        return

    if not usuario or not getattr(usuario, 'receber_push', False):

        return

    if condominio is not None and not _usuario_pertence_condominio(usuario, condominio):

        return

    payload = json.dumps({

        'title': title,

        'body': body,

        'icon': icon,

        'url': url

    })

    inscricao_ids = list(PushSubscription.objects.filter(usuario=usuario).values_list('id', flat=True))

    if not inscricao_ids:

        return

    if getattr(settings, 'WEBPUSH_ASYNC', True):

        t = threading.Thread(

            target=_enviar_push_thread,

            args=(usuario.id, payload, inscricao_ids, True),

            daemon=True

        )

        t.start()

    else:

        _enviar_push_thread(usuario.id, payload, inscricao_ids, em_thread=False)


def disparar_push_individual(usuario, titulo, mensagem, link, condominio=None):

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

    payload = json.dumps({

        'titulo': titulo,

        'mensagem': mensagem,

        'link': link

    })

    if getattr(settings, 'WEBPUSH_ASYNC', True):

        t = threading.Thread(

            target=_enviar_push_thread,

            args=(usuario.id, payload, inscricao_ids, True),

            daemon=True

        )

        t.start()

        print("  Thread de push disparada em background.")

    else:

        _enviar_push_thread(usuario.id, payload, inscricao_ids, em_thread=False)

        print("  Push executado de forma síncrona.")

    print("==========================================\n")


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


def morador_elegivel_pauta(morador, pauta):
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
        bloco_alvo = (pauta.bloco_alvo or '').strip()
        bloco_morador = (morador.bloco or '').strip()
        return bool(bloco_alvo) and bloco_morador == bloco_alvo

    if abrangencia == 'MANUAL':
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
        moradores_elegiveis = qs
    elif abrangencia == 'BLOCO':
        bloco_alvo = (pauta.bloco_alvo or '').strip()
        if not bloco_alvo:
            moradores_elegiveis = qs.none()
        else:
            moradores_elegiveis = qs.filter(bloco__iexact=bloco_alvo)
    elif abrangencia == 'MANUAL':
        autorizados_ids = pauta.votos_autorizados.filter(
            condominio_id=pauta.condominio_id,
        ).values_list('id', flat=True)
        moradores_elegiveis = qs.filter(id__in=autorizados_ids)
    else:
        moradores_elegiveis = qs.none()

    unidades_elegiveis = {
        ((bloco or '').strip().upper(), (apartamento or '').strip().upper())
        for bloco, apartamento in moradores_elegiveis.values_list('bloco', 'apartamento')
        if (apartamento or '').strip()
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
