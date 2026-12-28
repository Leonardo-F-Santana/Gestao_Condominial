from django.conf import settings

from .models import Notificacao
from .utils import resolver_condominio_ativo

def condominio_info(request):

    vapid_public_key = getattr(settings, 'VAPID_PUBLIC_KEY', '')

    if request.user.is_authenticated:

        condominio = resolver_condominio_ativo(request)

        if condominio:

            return {'condominio_atual': condominio, 'VAPID_PUBLIC_KEY': vapid_public_key}

    return {'condominio_atual': None, 'VAPID_PUBLIC_KEY': vapid_public_key}

def notificacoes(request):

    pass

    if request.user.is_authenticated:

        try:
            from .models import Notificacao, Mensagem, Cobranca, Pauta, Voto
            from django.utils import timezone

            cobrancas_pendentes_count = 0
            votacoes_pendentes_count = 0

            try:
                morador = getattr(request.user, 'morador', None)
                if morador:
                    cobrancas_pendentes_count = Cobranca.objects.filter(
                        morador=morador, status__in=['PENDENTE', 'ATRASADO']
                    ).count()
                    
                    if morador.condominio_id and morador.status_aprovacao == 'APROVADO':
                        from django.db.models import Q
                        agora = timezone.now()
                        bloco_morador = (morador.bloco or '').strip()
                        apto_morador = (morador.apartamento or '').strip()
                        filtro_abrangencia = Q(abrangencia='GERAL') | Q(abrangencia='MANUAL', votos_autorizados=morador)
                        if bloco_morador:
                            filtro_abrangencia |= Q(abrangencia='BLOCO', bloco_alvo__iexact=bloco_morador)

                        pautas_ativas = Pauta.objects.filter(
                            condominio=morador.condominio,
                            data_inicio__lte=agora,
                            data_fim__gt=agora,
                        ).filter(filtro_abrangencia).distinct()

                        if apto_morador:
                            pautas_votadas_ids = Voto.objects.filter(
                                pauta__in=pautas_ativas,
                                bloco__iexact=bloco_morador,
                                apartamento__iexact=apto_morador,
                            ).values_list('pauta_id', flat=True)
                            votacoes_pendentes_count = pautas_ativas.exclude(id__in=pautas_votadas_ids).count()
                        else:
                            votacoes_pendentes_count = pautas_ativas.count()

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

