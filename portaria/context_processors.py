from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Q

from .models import Notificacao
from .utils import (
    condominio_logo_disponivel,
    obter_pautas_pendentes_morador,
    resolver_condominio_ativo,
    usuario_pode_usar_modo_morador,
    usuario_pode_voltar_modo_sindico,
)


def _obter_morador_usuario(user):
    if not user or not getattr(user, 'is_authenticated', False):
        return None
    try:
        return user.morador
    except (ObjectDoesNotExist, AttributeError):
        return None


def condominio_info(request):

    vapid_public_key = getattr(settings, 'VAPID_PUBLIC_KEY', '')

    if request.user.is_authenticated:

        pode_usar_modo_morador = usuario_pode_usar_modo_morador(request.user)
        pode_voltar_modo_sindico = usuario_pode_voltar_modo_sindico(request.user)

        condominio = None
        if getattr(request, 'path', '').startswith('/morador/'):
            morador = _obter_morador_usuario(request.user)
            if morador and getattr(morador, 'condominio_id', None):
                # Em /morador/, usa exclusivamente o condomínio da ficha Morador
                # sem ler nem sobrescrever request.session['condominio_ativo_id'].
                condominio = morador.condominio

        if condominio is None:
            condominio = resolver_condominio_ativo(request)

        if condominio:

            return {
                'condominio_atual': condominio,
                'condominio_atual_logo_disponivel': condominio_logo_disponivel(condominio),
                'VAPID_PUBLIC_KEY': vapid_public_key,
                'pode_usar_modo_morador': pode_usar_modo_morador,
                'pode_voltar_modo_sindico': pode_voltar_modo_sindico,
            }

        return {
            'condominio_atual': None,
            'condominio_atual_logo_disponivel': False,
            'VAPID_PUBLIC_KEY': vapid_public_key,
            'pode_usar_modo_morador': pode_usar_modo_morador,
            'pode_voltar_modo_sindico': pode_voltar_modo_sindico,
        }

    return {
        'condominio_atual': None,
        'condominio_atual_logo_disponivel': False,
        'VAPID_PUBLIC_KEY': vapid_public_key,
        'pode_usar_modo_morador': False,
        'pode_voltar_modo_sindico': False,
    }


def notificacoes(request):

    if request.user.is_authenticated:

        try:
            from .models import Notificacao, Mensagem, Cobranca

            cobrancas_pendentes_count = 0
            votacoes_pendentes_count = 0
            morador = _obter_morador_usuario(request.user)

            try:
                if morador and getattr(morador, 'condominio_id', None):
                    cobrancas_pendentes_count = Cobranca.objects.filter(
                        morador=morador,
                        condominio_id=morador.condominio_id,
                        status__in=['PENDENTE', 'ATRASADO'],
                    ).count()
                    votacoes_pendentes_count = len(obter_pautas_pendentes_morador(morador))

            except Exception:
                pass

            if (
                getattr(request, 'path', '').startswith('/morador/')
                and morador
                and getattr(morador, 'condominio_id', None)
            ):
                if usuario_pode_voltar_modo_sindico(request.user):
                    notifs_qs = Notificacao.objects.filter(
                        usuario=request.user,
                        condominio_id=morador.condominio_id,
                        lida=False,
                    )
                else:
                    notifs_qs = Notificacao.objects.filter(
                        usuario=request.user,
                        lida=False,
                    ).filter(
                        Q(condominio_id=morador.condominio_id) | Q(condominio__isnull=True)
                    )
                mensagens_nao_lidas = Mensagem.objects.filter(
                    destinatario=request.user,
                    condominio_id=morador.condominio_id,
                    lida=False,
                ).count()
            else:
                notifs_qs = Notificacao.objects.filter(usuario=request.user, lida=False)
                mensagens_nao_lidas = Mensagem.objects.filter(
                    destinatario=request.user, lida=False
                ).count()

            return {
                'notificacoes': notifs_qs,
                'mensagens_nao_lidas': mensagens_nao_lidas,
                'cobrancas_pendentes_count': cobrancas_pendentes_count,
                'votacoes_pendentes_count': votacoes_pendentes_count,
            }

        except ImportError:

            pass

    return {
        'notificacoes': [],
        'mensagens_nao_lidas': 0,
        'cobrancas_pendentes_count': 0,
        'votacoes_pendentes_count': 0,
    }

