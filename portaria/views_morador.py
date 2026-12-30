from django.shortcuts import render, redirect, get_object_or_404

from django.contrib.auth.decorators import login_required

from django.contrib.auth import get_user_model

from django.contrib import messages

from django.core.paginator import Paginator

from django.utils import timezone
from django.db import transaction
from datetime import datetime
from django.conf import settings

from .models import (

    Condominio, Morador, Encomenda, Solicitacao, Aviso, Notificacao, Sindico, AreaComum, Reserva, Mensagem, Ocorrencia, PushSubscription, Cobranca, FeedbackMorador

)

from django.core.exceptions import ValidationError

from .utils import (
    criar_reserva_area_comum,
    gerar_token_convite_reserva,
    obter_morador_aprovado,
    resolver_condominio_ativo,
    usuario_pode_voltar_modo_sindico,
)

from .validators import validar_upload_documento, validar_upload_imagem

from django.db.models import Q

import json

from django.http import JsonResponse

def get_morador_from_user(user):

    pass

    try:

        return user.morador

    except (Morador.DoesNotExist, AttributeError):

        return None

def _notificacoes_morador_qs(user, morador):
    """
    Escopa notificações do portal do morador:
    - Para síndico no Modo Morador: estritamente o condomínio da ficha Morador
      (nunca vaza nem marca como lidas notificações de outros condomínios gerenciados).
    - Para morador comum: condomínio do morador ou notificações legadas sem condomínio.
    """
    qs = Notificacao.objects.filter(usuario=user)
    if not morador or not getattr(morador, 'condominio_id', None):
        return qs.none()
    if usuario_pode_voltar_modo_sindico(user):
        return qs.filter(condominio_id=morador.condominio_id)
    return qs.filter(Q(condominio_id=morador.condominio_id) | Q(condominio__isnull=True))


def morador_required(view_func):

    def wrapper(request, *args, **kwargs):

        user = request.user
        tipo = getattr(user, 'tipo_usuario', '')
        morador = get_morador_from_user(user)

        # Síndico em Duplo Papel: exige Morador aprovado; se não tiver, volta ao painel SEM logout
        if tipo == 'sindico':
            morador_aprovado = obter_morador_aprovado(user)
            if not morador_aprovado:
                messages.warning(
                    request,
                    "Para acessar o Modo Morador, é necessário possuir um cadastro de morador aprovado vinculado à sua conta.",
                )
                return redirect('sindico_painel')
            request.morador = morador_aprovado
            return view_func(request, *args, **kwargs)

        if user.is_superuser and not morador:
            return redirect('admin:index')

        if tipo not in ('morador', '') and not user.is_superuser:
            messages.error(request, "Você não tem acesso ao portal do morador.")
            return redirect('home')

        if not morador or not getattr(morador, 'condominio_id', None):

            messages.error(request, "Você não tem acesso ao portal do morador.")

            from django.contrib.auth import logout

            logout(request)

            return redirect('login')

        status = getattr(morador, 'status_aprovacao', 'APROVADO')

        if status == 'AGUARDANDO':

            return render(request, 'morador/aguardando_aprovacao.html', {'morador': morador})

        if status != 'APROVADO':

            messages.error(
                request,
                "Seu acesso ao portal do morador está inativo ou não foi aprovado. Entre em contato com a administração.",
            )

            from django.contrib.auth import logout

            logout(request)

            return redirect('login')

        request.morador = morador

        return view_func(request, *args, **kwargs)

    return login_required(wrapper)

def get_morador_ativo(request):

    pass

    if request.user.is_authenticated:

        try:

            return request.user.morador

        except Morador.DoesNotExist:

            pass

    return None

def get_condominio_ativo(request):

    pass

    return resolver_condominio_ativo(request)

def notificar_sindicos_do_condominio(condominio, tipo, titulo, mensagem, link, tag=None, icon=None, excluir_usuario_id=None):

    pass

    if not condominio:

        return

    User_model = get_user_model()

    sindicos = User_model.objects.filter(condominios=condominio, tipo_usuario='sindico')

    if excluir_usuario_id is not None:

        sindicos = sindicos.exclude(id=excluir_usuario_id)

    mensagem_final = f"[{titulo}] {mensagem}" if titulo else mensagem

    notificacoes = [

        Notificacao(

            usuario=sindico,

            condominio=condominio,

            tipo=tipo,

            mensagem=mensagem_final[:199],                                       

            link=link

        ) for sindico in sindicos

    ]

    if notificacoes:

        Notificacao.objects.bulk_create(notificacoes)

    from .utils import disparar_push_individual, obter_icone_push_condominio

    icone_final = icon or obter_icone_push_condominio(condominio)

    for sindico in sindicos:

        disparar_push_individual(

            sindico,

            titulo=titulo or 'Nova Notificação',

            mensagem=mensagem,

            link=link,

            condominio=condominio,

            icon=icone_final,

            tag=tag,

        )

def morador_context(request, extra_context=None, active_page=None):

    pass

    morador = getattr(request, 'morador', None) or get_morador_ativo(request)

    condominio = morador.condominio if (morador and getattr(morador, 'condominio_id', None)) else None

    context = {

        'morador': morador,

        'condominio': condominio,

        'active_page': active_page,

    }

    if request.user.is_authenticated:

        context['notificacoes_nao_lidas'] = _notificacoes_morador_qs(
            request.user, morador
        ).filter(lida=False).count()

        context['mensagens_nao_lidas'] = (
            Mensagem.objects.filter(
                destinatario=request.user, condominio=condominio, lida=False
            ).count()
            if condominio
            else 0
        )

        context['VAPID_PUBLIC_KEY'] = getattr(settings, 'VAPID_PUBLIC_KEY', '')

    if extra_context:

        context.update(extra_context)

    return context

@morador_required

def portal_home(request):

    pass

    if request.user.is_superuser:

        return redirect('admin:index')

    morador = request.morador

    encomendas_pendentes = Encomenda.objects.filter(

        morador=morador,

        entregue=False

    ).count()

    solicitacoes_pendentes = Solicitacao.objects.filter(

        morador=morador,

        status='PENDENTE'

    ).count()

    avisos_nao_lidos = _notificacoes_morador_qs(request.user, morador).filter(

        tipo='aviso',

        lida=False

    ).count()

    solicitacoes_recentes = Solicitacao.objects.filter(

        morador=morador

    ).order_by('-data_criacao')[:5]

    avisos = Aviso.objects.filter(condominio=morador.condominio, ativo=True)[:3]

    cobrancas_pendentes = Cobranca.objects.filter(

        morador=morador,

        condominio=morador.condominio,

        status__in=['PENDENTE', 'ATRASADO']

    ).count()

    notificacoes_documentos = _notificacoes_morador_qs(request.user, morador).filter(
        tipo='aviso',
        lida=False,
        mensagem__icontains='documento'
    ).count()

    context = {

        'morador': morador,

        'encomendas_pendentes': encomendas_pendentes,

        'solicitacoes_pendentes': solicitacoes_pendentes,

        'avisos_nao_lidos': avisos_nao_lidos,

        'solicitacoes_recentes': solicitacoes_recentes,

        'avisos': avisos,

        'cobrancas_pendentes': cobrancas_pendentes,

        'notificacoes_documentos': notificacoes_documentos,

    }

    visitante_id = request.GET.get('visitante_id')

    if visitante_id:

        from .models import Visitante

        try:

            visitante = Visitante.objects.get(

                id=visitante_id,

                morador_responsavel=morador

            )

            context['visitante_detalhes'] = visitante

            context['abrir_modal_visitante'] = True

        except Visitante.DoesNotExist:

            pass

    return render(request, 'morador/portal_home.html', context)

@morador_required

def minhas_cobrancas(request):

    pass

    morador = request.morador

    if request.method == 'POST':

        action = request.POST.get('action')

        if action == 'avisar_pagamento':

            cobranca_id = request.POST.get('cobranca_id')

            cobranca = get_object_or_404(Cobranca, id=cobranca_id, morador=morador)

            comprovante = request.FILES.get('comprovante')

            if comprovante:

                try:

                    validar_upload_documento(comprovante, max_mb=5)

                except ValidationError as e:

                    messages.error(request, " ".join(e.messages))

                    return redirect('morador_cobrancas')

                cobranca.comprovante = comprovante

            cobranca.status = 'EM_ANALISE'

            cobranca.save()

            notificar_sindicos_do_condominio(

                condominio=morador.condominio,

                tipo='geral',

                titulo='Aviso de Pagamento',

                mensagem=f'O morador {morador.nome} ({morador.bloco}-{morador.apartamento}) informou o pagamento de uma cobrança.',

                link='/sindico/financeiro/'

            )

            messages.success(request, 'Aviso de pagamento enviado com sucesso. O síndico analisará o comprovante.')

            return redirect('morador_cobrancas')

    status_filter = request.GET.get('status')

    data_inicio = request.GET.get('data_inicio')

    data_fim = request.GET.get('data_fim')

    queryset = Cobranca.objects.filter(

        morador=morador,

        condominio=morador.condominio

    )

    if status_filter:

        queryset = queryset.filter(status=status_filter)

    if data_inicio:

        queryset = queryset.filter(data_vencimento__gte=data_inicio)

    if data_fim:

        queryset = queryset.filter(data_vencimento__lte=data_fim)

    cobrancas_list = queryset.order_by('-data_criacao')

    paginator = Paginator(cobrancas_list, 10)

    page_number = request.GET.get('page')

    cobrancas = paginator.get_page(page_number)

    context = morador_context(request, {

        'cobrancas': cobrancas,

    }, active_page='cobrancas')

    return render(request, 'morador/cobrancas.html', context)

@morador_required

def minhas_encomendas(request):

    pass

    morador = request.morador

    status = request.GET.get('status', 'pendentes')

    if status == 'entregues':

        encomendas_list = Encomenda.objects.filter(

            morador=morador,

            entregue=True

        ).order_by('-data_entrega')

    else:

        encomendas_list = Encomenda.objects.filter(

            morador=morador,

            entregue=False

        ).order_by('-data_chegada')

    paginator = Paginator(encomendas_list, 10)

    page_number = request.GET.get('page')

    encomendas = paginator.get_page(page_number)

    context = {

        'morador': morador,

        'encomendas': encomendas,

        'status_filtro': status,

    }

    return render(request, 'morador/encomendas.html', context)

@morador_required

def minhas_solicitacoes(request):

    pass

    morador = request.morador

    _notificacoes_morador_qs(request.user, morador).filter(

        tipo='resposta_solicitacao', lida=False

    ).update(lida=True)

    solicitacoes_list = Solicitacao.objects.filter(

        morador=morador

    ).order_by('-data_criacao')

    tipo = request.GET.get('tipo')

    status = request.GET.get('status')

    if tipo:

        solicitacoes_list = solicitacoes_list.filter(tipo=tipo)

    if status:

        solicitacoes_list = solicitacoes_list.filter(status=status)

    paginator = Paginator(solicitacoes_list, 10)

    page_number = request.GET.get('page')

    solicitacoes = paginator.get_page(page_number)

    context = {

        'morador': morador,

        'solicitacoes': solicitacoes,

        'tipo_filtro': tipo,

        'status_filtro': status,

    }

    return render(request, 'morador/solicitacoes.html', context)

@morador_required

def nova_solicitacao(request):

    pass

    morador = request.morador

    if request.method == 'POST':

        tipo = request.POST.get('tipo')

        descricao = request.POST.get('descricao')

        arquivo = request.FILES.get('arquivo')

        if arquivo:

            try:

                validar_upload_documento(arquivo, max_mb=5)

            except ValidationError as e:

                messages.error(request, " ".join(e.messages))

                return redirect('morador_nova_solicitacao')

        if tipo and descricao:

            sol_kwargs = dict(

                tipo=tipo,

                descricao=descricao,

                morador=morador,

                criado_por=request.user,

                condominio=morador.condominio,

            )

            if arquivo:

                sol_kwargs['arquivo'] = arquivo

            solicitacao = Solicitacao.objects.create(**sol_kwargs)

            notificar_sindicos_do_condominio(

                condominio=morador.condominio,

                tipo='solicitacao',

                titulo='Nova Solicitação de Manutenção',

                mensagem=f'O morador {request.user.first_name} abriu um chamado para a unidade {morador.bloco}/{morador.apartamento}.',

                link='/sindico/solicitacoes/',

                tag=f'solicitacao-{solicitacao.id}',

            )

            if tipo == 'MUDANCA':

                from .utils import notificar_portaria_do_condominio

                unidade_label = f"{morador.bloco}/{morador.apartamento}" if morador.bloco else morador.apartamento

                notificar_portaria_do_condominio(

                    condominio=morador.condominio,

                    titulo='Nova Solicitação de Mudança',

                    mensagem=f'Unidade {unidade_label} solicitou mudança: {descricao[:80]}',

                    link='/historico_solicitacoes/',

                    tag=f'solicitacao-{solicitacao.id}',

                )

            messages.success(request, f"Solicitação #{solicitacao.id} criada com sucesso!")

            return redirect('morador_solicitacoes')

        else:

            messages.error(request, "Preencha todos os campos obrigatórios.")

    context = {

        'morador': morador,

        'tipos': Solicitacao.TIPOS_CHOICES,

    }

    return render(request, 'morador/nova_solicitacao.html', context)

@morador_required

def ver_solicitacao(request, id):

    pass

    morador = request.morador

    solicitacao = get_object_or_404(Solicitacao, id=id, morador=morador)

    context = {

        'morador': morador,

        'solicitacao': solicitacao,

    }

    return render(request, 'morador/ver_solicitacao.html', context)

@morador_required

def avisos(request):

    pass

    morador = request.morador

    avisos_list = Aviso.objects.filter(

        ativo=True, condominio=morador.condominio

    ).order_by('-data_publicacao')

    paginator = Paginator(avisos_list, 10)

    page_number = request.GET.get('page')

    avisos = paginator.get_page(page_number)

    context = {

        'morador': morador,

        'avisos': avisos,

    }

    response = render(request, 'morador/avisos.html', context)

    _notificacoes_morador_qs(request.user, morador).filter(

        tipo='aviso', lida=False

    ).update(lida=True)

    return response

@morador_required

def areas_disponiveis(request):

    pass

    morador = request.morador

    areas = AreaComum.objects.filter(

        condominio=morador.condominio, ativo=True

    )

    context = {

        'morador': morador,

        'areas': areas,

    }

    return render(request, 'morador/areas_disponiveis.html', context)

@morador_required

def fazer_reserva(request, area_id):

    pass

    morador = request.morador

    area = get_object_or_404(AreaComum, id=area_id, condominio=morador.condominio, ativo=True)

    if request.method == 'POST':

        data = request.POST.get('data')

        observacoes = request.POST.get('observacoes', '')
        
        lista_convidados = request.POST.get('lista_convidados', '')

        if data:
            try:
                data_obj = datetime.strptime(data, "%Y-%m-%d").date()
            except ValueError:
                messages.error(request, 'Data inválida. Selecione uma data válida.')
                return redirect('morador_fazer_reserva', area_id=area.id)

            # Regra de Segurança: Trava temporal para lista de convidados
            if data_obj <= timezone.now().date() and lista_convidados:
                messages.error(request, "Não é possível adicionar convidados para eventos de hoje ou do passado.")
                return redirect('morador_fazer_reserva', area_id=area.id)

            reserva, criada = criar_reserva_area_comum(
                area_id=area.id,
                morador=morador,
                data=data_obj,
                horario_inicio=area.horario_abertura,
                horario_fim=area.horario_fechamento,
                observacoes=observacoes,
                lista_convidados=lista_convidados,
            )

            if not criada:

                messages.error(request, 'Esta data já está reservada. Escolha outra data disponível.')

            else:

                notificar_sindicos_do_condominio(

                    condominio=morador.condominio,

                    tipo='reserva',

                    titulo='Nova Reserva',

                    mensagem=f'O morador {morador.nome[:20]} solicitou a reserva de {area.nome}.',

                    link='/sindico/reservas/'

                )

                messages.success(request, f'Reserva de {area.nome} para {data} solicitada com sucesso!')

                return redirect('morador_reservas')

        else:

            messages.error(request, 'Selecione uma data.')

    datas_bloqueadas = list(

        Reserva.objects.filter(

            area=area,

            data__gte=timezone.now().date(),

            status__in=['PENDENTE', 'APROVADA'],

        ).values_list('data', flat=True).distinct()

    )

    datas_bloqueadas_str = [d.strftime('%Y-%m-%d') for d in datas_bloqueadas]

    reservas_existentes = Reserva.objects.filter(

        area=area,

        data__gte=timezone.now().date(),

        status__in=['PENDENTE', 'APROVADA'],

    ).select_related('morador').order_by('data')[:20]

    context = {

        'morador': morador,

        'area': area,

        'reservas_existentes': reservas_existentes,

        'datas_bloqueadas': datas_bloqueadas_str,

        'datas_bloqueadas_json': datas_bloqueadas_str,

    }

    return render(request, 'morador/fazer_reserva.html', context)

@morador_required

def minhas_reservas(request):

    pass

    morador = request.morador

    _notificacoes_morador_qs(request.user, morador).filter(

        tipo='reserva', lida=False

    ).update(lida=True)

    reservas_list = Reserva.objects.filter(

        morador=morador

    ).select_related('area').order_by('-data')

    status_filtro = request.GET.get('status')

    if status_filtro:

        reservas_list = reservas_list.filter(status=status_filtro)

    area_filtro = request.GET.get('area')

    if area_filtro:

        reservas_list = reservas_list.filter(area_id=area_filtro)

    areas = AreaComum.objects.filter(

        condominio=morador.condominio, ativo=True

    ).order_by('nome') if morador.condominio else AreaComum.objects.none()

    paginator = Paginator(reservas_list, 10)

    page_number = request.GET.get('page')

    reservas = paginator.get_page(page_number)

    for r in reservas:

        r.convite_token = gerar_token_convite_reserva(r.id)

    context = {

        'morador': morador,

        'reservas': reservas,

        'status_filtro': status_filtro,

        'area_filtro': area_filtro,

        'areas': areas,

    }

    return render(request, 'morador/reservas.html', context)

@morador_required

def cancelar_reserva(request, reserva_id):

    pass

    morador = request.morador

    reserva = get_object_or_404(Reserva, id=reserva_id, morador=morador)

    if reserva.status == 'PENDENTE':

        reserva.status = 'CANCELADA'

        reserva.save()

        messages.success(request, 'Reserva cancelada.')

    else:

        messages.error(request, 'Só é possível cancelar reservas pendentes.')

    return redirect('morador_reservas')

@morador_required
def editar_lista_convidados(request, reserva_id):
    morador = request.morador
    reserva = get_object_or_404(Reserva, id=reserva_id, morador=morador)

    if request.method == 'POST':
        lista_convidados = request.POST.get('lista_convidados', '')
        
        from django.utils import timezone
        import datetime
        
        # Validar data
        if reserva.data <= timezone.now().date():
            messages.error(request, 'A lista de convidados foi bloqueada para edição pois o evento é hoje ou já ocorreu.')
            return redirect('morador_reservas')
            
        reserva.lista_convidados = lista_convidados
        reserva.save()

        if reserva.status == 'APROVADA' and lista_convidados.strip():
            from .utils import notificar_portaria_do_condominio

            unidade_label = f"{morador.bloco}/{morador.apartamento}" if morador.bloco else morador.apartamento
            notificar_portaria_do_condominio(
                condominio=morador.condominio,
                titulo='Lista de Convidados Atualizada',
                mensagem=f'A unidade {unidade_label} atualizou os convidados de {reserva.area.nome} ({reserva.data.strftime("%d/%m")}).',
                link='/',
                tag=f'reserva-convidados-{reserva.id}',
            )

        messages.success(request, 'Lista de convidados atualizada com sucesso.')
        
    return redirect('morador_reservas')

@morador_required

def mensagens(request):

    pass

    morador = request.morador

    usuario = request.user

    condominio = morador.condominio

    if not condominio:

        messages.error(request, 'Condomínio não identificado.')

        return redirect('morador_home')

    if request.method == 'POST':

        destinatario_id = request.POST.get('destinatario_id')

        conteudo = request.POST.get('conteudo', '').strip()

        resposta_a_id = request.POST.get('resposta_a')

        if destinatario_id and conteudo:

            destinatario_id_str = str(destinatario_id).strip()

            if not destinatario_id_str.isdigit() or int(destinatario_id_str) == usuario.id:

                messages.error(request, 'Destinatário inválido para o seu condomínio.')

                return redirect('morador_mensagens')

            from django.contrib.auth import get_user_model

            User = get_user_model()

            destinatario = User.objects.filter(

                Q(condominios=condominio)

                | Q(sindico__condominio=condominio)

                | Q(porteiro_perfil__condominio=condominio),

                id=int(destinatario_id_str),

                tipo_usuario__in=['sindico', 'porteiro'],

            ).exclude(id=usuario.id).distinct().first()

            if not destinatario:

                messages.error(request, 'Destinatário inválido para o seu condomínio.')

                return redirect('morador_mensagens')

            reply_to = None

            if resposta_a_id:

                reply_to = Mensagem.objects.filter(

                    id=resposta_a_id,

                    condominio=condominio,

                ).filter(

                    Q(remetente=usuario) | Q(destinatario=usuario)

                ).first()

                if not reply_to:

                    messages.error(request, 'Mensagem de referência inválida.')

                    return redirect('morador_mensagens')

            Mensagem.objects.create(

                condominio=condominio,

                remetente=usuario,

                destinatario=destinatario,

                conteudo=conteudo,

                resposta_a=reply_to

            )

            remetente_nome = request.user.first_name or request.user.username

            if getattr(destinatario, 'tipo_usuario', '') == 'porteiro':

                from .utils import notificar_portaria_do_condominio

                unidade_label = f"{morador.bloco}/{morador.apartamento}" if morador.bloco else morador.apartamento

                notificar_portaria_do_condominio(

                    condominio=condominio,

                    titulo='Nova Mensagem de Morador',

                    mensagem=f'Enviada por {remetente_nome} ({unidade_label}): {conteudo[:80]}',

                    link='/mensagens/',

                    tag=f'msg-portaria-u{request.user.id}',

                )

            else:

                notificar_sindicos_do_condominio(

                    condominio=condominio,

                    tipo='aviso',

                    titulo='Nova Mensagem Recebida',

                    mensagem=f"Enviada pelo morador {remetente_nome}.",

                    link="/sindico/mensagens/",

                    tag=f'msg-sindico-u{request.user.id}',

                    excluir_usuario_id=usuario.id,

                )

            messages.success(request, 'Mensagem enviada com sucesso!')

            return redirect('morador_mensagens')

        else:

            messages.error(request, 'Destinatário e conteúdo são obrigatórios.')

    Mensagem.objects.filter(condominio=condominio, destinatario=usuario, lida=False).update(lida=True)

    mensagens_list = Mensagem.objects.filter(

        Q(remetente=usuario) | Q(destinatario=usuario),

        condominio=condominio

    ).select_related('remetente', 'destinatario').order_by('-data_envio')

    from django.contrib.auth import get_user_model

    User = get_user_model()

    destinatarios_possiveis = User.objects.filter(

        Q(condominios=condominio)

        | Q(sindico__condominio=condominio)

        | Q(porteiro_perfil__condominio=condominio),

        tipo_usuario__in=['sindico', 'porteiro']

    ).exclude(id=usuario.id).distinct()

    conversas = {}

    for msg in mensagens_list:

        outro_usuario = msg.destinatario if msg.remetente == usuario else msg.remetente

        if outro_usuario not in conversas:

            conversas[outro_usuario] = []

        conversas[outro_usuario].append(msg)

    for k in conversas:

        conversas[k] = list(reversed(conversas[k]))

    context = morador_context(request, {

        'conversas': conversas,

        'destinatarios': destinatarios_possiveis,

    }, active_page='mensagens')

    return render(request, 'morador/mensagens.html', context)

@morador_required

def ocorrencias(request):

    morador = request.morador

    condominio = morador.condominio

    if request.method == 'POST':

        infrator = request.POST.get('infrator', '').strip()

        descricao = request.POST.get('descricao', '').strip()

        foto = request.FILES.get('foto')

        if foto:

            try:

                validar_upload_documento(foto, max_mb=5)

            except ValidationError as e:

                messages.error(request, " ".join(e.messages))

                return redirect('morador_ocorrencias')

        if descricao:

            ocorrencia = Ocorrencia.objects.create(

                condominio=condominio,

                autor=morador,

                infrator=infrator,

                descricao=descricao,

                foto=foto

            )

            notificar_sindicos_do_condominio(

                condominio=condominio,

                tipo='ocorrencia',

                titulo='Nova Ocorrência',

                mensagem=f'O morador {request.user.first_name} abriu um chamado para a unidade {morador.bloco}/{morador.apartamento}.',

                link='/sindico/ocorrencias/'

            )

            messages.success(request, 'Ocorrência registrada com sucesso.')

            return redirect('morador_ocorrencias')

        else:

            messages.error(request, 'A descrição da ocorrência é obrigatória.')

    ocorrencias_list = Ocorrencia.objects.filter(condominio=condominio, autor=morador).order_by('-data_registro')

    context = morador_context(request, {

        'ocorrencias': ocorrencias_list,

    }, active_page='ocorrencias')

    return render(request, 'morador/ocorrencias.html', context)

from .forms import MoradorPerfilForm

@morador_required

def editar_perfil_morador(request):

    pass

    morador = request.morador

    if request.method == 'POST':

        form = MoradorPerfilForm(request.POST, instance=morador, user=request.user)

        if form.is_valid():

            form.save()

            messages.success(request, 'Perfil atualizado com sucesso!')

            return redirect('editar_perfil_morador')

    else:

        form = MoradorPerfilForm(instance=morador, user=request.user)

    context = morador_context(request, {

        'form': form,

    }, active_page='perfil')

    return render(request, 'morador/editar_perfil.html', context)

@morador_required

def documentos_morador(request):

    pass

    morador = request.morador

    from .models import DocumentoCondominio

    documentos = DocumentoCondominio.objects.filter(

        condominio=morador.condominio

    ).order_by('-data_upload')

    categoria = request.GET.get('categoria', '')

    if categoria:

        documentos = documentos.filter(categoria=categoria)

    context = {

        'morador': morador,

        'documentos': documentos,

        'categoria_filtro': categoria,

        'categorias': DocumentoCondominio.CATEGORIA_CHOICES,

    }

    return render(request, 'morador/central_documentos.html', context)

@login_required

def completar_cadastro(request):

    pass

    if getattr(request.user, 'tipo_usuario', '') != 'morador':

        return redirect('home')

    if hasattr(request.user, 'morador') and request.user.morador:

        return redirect('morador_home')

    condominios_ativos = Condominio.objects.filter(ativo=True).order_by('nome')

    convite_condominio_id = request.session.get('condominio_convite_id')

    if request.method == 'POST':

        condominio_id = request.POST.get('condominio')

        bloco = request.POST.get('bloco', '').strip()

        apartamento = request.POST.get('apartamento', '').strip()

        telefone = request.POST.get('telefone', '').strip()

        if condominio_id and apartamento:

            condominio = get_object_or_404(Condominio, id=condominio_id, ativo=True)

            morador = Morador.objects.create(

                condominio=condominio,

                usuario=request.user,

                nome=request.user.get_full_name() or request.user.username,

                cpf='',                                                                        

                telefone=telefone,

                email=request.user.email,

                bloco=bloco,

                apartamento=apartamento,

                status_aprovacao='AGUARDANDO'

            )

            request.user.condominios.add(condominio)

            notificar_sindicos_do_condominio(

                condominio=condominio,

                tipo='geral',

                titulo='Novo cadastro de Morador via Social',

                mensagem=f"{request.user.get_full_name() or request.user.username} ({bloco}-{apartamento}) aguarda sua aprovação.",

                link='/sindico/moradores/'

            )

            messages.success(request, 'Seu perfil foi completado! Você poderá acessar o portal assim que o síndico aprovar.')

            return redirect('morador_home')

        else:

            messages.error(request, 'Condomínio e Apartamento são campos obrigatórios.')

    return render(request, 'morador/completar_cadastro.html', {

        'condominios': condominios_ativos,

        'user_name': request.user.get_full_name() or request.user.username,

        'convite_condominio_id': convite_condominio_id,

    })

from django.views.decorators.http import require_POST


@login_required
@require_POST
def atualizar_preferencia_push(request):

    pass

    if request.user.is_authenticated and request.method == 'POST':

        try:

            data = json.loads(request.body)

            raw_valor = data.get('valor', False)

            if isinstance(raw_valor, str):

                valor = raw_valor.strip().lower() in ('true', '1', 'yes', 'on')

            else:

                valor = bool(raw_valor)

            request.user.receber_push = valor

            request.user.save(update_fields=['receber_push'])

            if not valor:

                endpoint = (data.get('endpoint') or '').strip()

                if endpoint:

                    PushSubscription.objects.filter(usuario=request.user, endpoint=endpoint).delete()

            return JsonResponse({'status': 'ok', 'receber_push': valor})

        except json.JSONDecodeError:

            return JsonResponse({'error': 'JSON Invalido'}, status=400)

    return JsonResponse({'error': 'Acesso negado'}, status=403)

@morador_required

def feedback_morador(request):

    morador = request.morador

    if request.method == 'POST':

        tipo = request.POST.get('tipo')

        assunto = request.POST.get('assunto')

        descricao = request.POST.get('descricao')

        anonimo = request.POST.get('anonimo') == 'on'

        foto = request.FILES.get('foto')

        if foto:

            try:

                validar_upload_imagem(foto, max_mb=5)

            except ValidationError as e:

                messages.error(request, " ".join(e.messages))

                return redirect('morador_feedback')

        if tipo and assunto and descricao:

            FeedbackMorador.objects.create(

                condominio=morador.condominio,

                morador=morador,

                tipo=tipo,

                assunto=assunto,

                descricao=descricao,

                foto=foto,

                anonimo=anonimo

            )

            notificar_sindicos_do_condominio(

                condominio=morador.condominio,

                tipo='geral',

                titulo=f'Novo Feedback: {tipo}',

                mensagem=f'Um novo feedback foi recebido: {assunto}',

                link='/sindico/feedbacks/'

            )

            messages.success(request, 'Feedback enviado com sucesso! Agradecemos sua contribuição.')

            return redirect('morador_feedback')

        else:

            messages.error(request, 'Preencha todos os campos obrigatórios.')

    feedbacks_list = FeedbackMorador.objects.filter(

        condominio=morador.condominio,

        morador=morador

    ).order_by('-data_envio')

    context = morador_context(request, {

        'feedbacks': feedbacks_list,

    }, active_page='feedback')

    return render(request, 'morador/feedback.html', context)

