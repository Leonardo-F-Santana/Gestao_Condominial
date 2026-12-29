from django.conf import settings

from .models import Notificacao
from .utils import (
    condominio_logo_disponivel,
    obter_pautas_pendentes_morador,
    resolver_condominio_ativo,
)

def condominio_info(request):

    vapid_public_key = getattr(settings, 'VAPID_PUBLIC_KEY', '')

    if request.user.is_authenticated:

        condominio = resolver_condominio_ativo(request)

        if condominio:

            return {
                'condominio_atual': condominio,
                'condominio_atual_logo_disponivel': condominio_logo_disponivel(condominio),
                'VAPID_PUBLIC_KEY': vapid_public_key,
            }

    return {
        'condominio_atual': None,
        'condominio_atual_logo_disponivel': False,
        'VAPID_PUBLIC_KEY': vapid_public_key,
    }

def notificacoes(request):

    pass

    if request.user.is_authenticated:

        try:
            from .models import Notificacao, Mensagem, Cobranca

            cobrancas_pendentes_count = 0
            votacoes_pendentes_count = 0

            try:
                morador = getattr(request.user, 'morador', None)
                if morador:
                    cobrancas_pendentes_count = Cobranca.objects.filter(
                        morador=morador, status__in=['PENDENTE', 'ATRASADO']
                    ).count()
                    votacoes_pendentes_count = len(obter_pautas_pendentes_morador(morador))

            except Exception:
                pass

            return {
                'notificacoes': Notificacao.objects.filter(usuario=request.user, lida=False),
                'mensagens_nao_lidas': Mensagem.objects.filter(destinatario=request.user, lida=False).count(),
                'cobrancas_pendentes_count': cobrancas_pendentes_count,
                'votacoes_pendentes_count': votacoes_pendentes_count,
            }

        except ImportError:

            pass

    return {'notificacoes': [], 'mensagens_nao_lidas': 0, 'cobrancas_pendentes_count': 0}

