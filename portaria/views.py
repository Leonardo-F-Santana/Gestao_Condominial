from django.shortcuts import render, redirect, get_object_or_404

from django.contrib.auth.decorators import login_required, user_passes_test

from django.contrib.auth import authenticate, login, logout, update_session_auth_hash

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.contrib.auth.forms import AuthenticationForm

from django.contrib import messages

from django.utils import timezone

from django.utils.timezone import localdate

import datetime

from django.db.models import Q, Count

from django.core.paginator import Paginator

from django.http import HttpResponse

from django.views.decorators.csrf import ensure_csrf_cookie, csrf_exempt

from django.views.decorators.cache import never_cache

from django.views.decorators.http import require_POST, require_http_methods

from django_ratelimit.decorators import ratelimit

from .models import Visitante, Morador, Encomenda, Solicitacao, Notificacao, Sindico, Porteiro, Condominio, Mensagem, PushSubscription, Reserva

from .utils import (
    condominio_logo_disponivel,
    disparar_push_em_lote,
    disparar_push_individual,
    enviar_push_teste_usuario,
    obter_caminho_logo_condominio,
    obter_icone_push_condominio,
    obter_morador_aprovado,
    resolver_condominio_ativo,
)

try:

    from django.template.loader import get_template

    from xhtml2pdf import pisa

except ImportError:

    pisa = None

def _gerar_pdf(request, template_name, context, filename):

    response = HttpResponse(content_type='application/pdf')

    response['Content-Disposition'] = f'attachment; filename="{filename}"'

    if not pisa:

        return HttpResponse("Erro: Biblioteca xhtml2pdf não instalada. Rode: pip install xhtml2pdf")

    template = get_template(template_name)

    html = template.render(context)

    pisa_status = pisa.CreatePDF(html, dest=response)

    if pisa_status.err:

        return HttpResponse(f'Erro ao gerar PDF: {pisa_status.err}')

    return response

def is_porteiro(user):

    pass

    if user.is_superuser:

        return True

    return getattr(user, 'tipo_usuario', '') == 'porteiro' or user.is_staff or user.groups.filter(name='Portaria').exists()

def is_portaria_ou_gestao(user):

    if user.is_superuser:

        return True

    if is_porteiro(user):

        return True

    return getattr(user, 'tipo_usuario', '') == 'sindico' or hasattr(user, 'sindico')

def get_condominio_porteiro(request):

    pass

    return resolver_condominio_ativo(request)

@never_cache

@ratelimit(key='ip', rate='5/m', method='POST', block=True)

def login_view(request):

    if request.user.is_authenticated:

        if request.user.is_superuser or request.user.is_staff:

            return redirect('/admin/')

        if getattr(request.user, 'tipo_usuario', '') == 'morador':

            if not hasattr(request.user, 'morador') or not request.user.morador:

                return redirect('completar_cadastro')

            return redirect('morador_home')

        if getattr(request.user, 'tipo_usuario', '') == 'sindico':

            condominio = resolver_condominio_ativo(request)

            if not condominio:

                logout(request)

                messages.error(request, "Seu usuário síndico não está vinculado a nenhum condomínio. Contate a administração.")

                return redirect('login')

            return redirect('sindico_home')

        if getattr(request.user, 'tipo_usuario', '') == 'zelador':
            return redirect('zelador_home')

        if is_porteiro(request.user):
            return redirect('home')

        logout(request)

        messages.error(request, "Seu usuário não possui perfil configurado. Contacte o administrador.")

        return redirect('login')

    if request.method == 'POST':

        form = AuthenticationForm(request, data=request.POST)

        if form.is_valid():

            user = form.get_user()

            login(request, user)

            if user.is_superuser or user.is_staff:

                return redirect('/admin/')

            if getattr(user, 'tipo_usuario', '') == 'morador':

                if not hasattr(user, 'morador') or not user.morador:

                    return redirect('completar_cadastro')

                return redirect('morador_home')

            if getattr(user, 'tipo_usuario', '') == 'sindico':

                condominio = resolver_condominio_ativo(request)

                if not condominio:

                    logout(request)

                    messages.error(request, "Seu usuário síndico não está vinculado a nenhum condomínio. Contate a administração.")

                    return redirect('login')

                return redirect('sindico_home')

            if getattr(user, 'tipo_usuario', '') == 'zelador':
                return redirect('zelador_home')

            if is_porteiro(user):
                return redirect('home')

            logout(request)

            messages.error(request, "Seu usuário não possui perfil configurado. Contacte o administrador.")

            return redirect('login')

        else:

            messages.error(request, "Usuário ou senha inválidos.")

    else:

        form = AuthenticationForm()

    return render(request, 'login.html', {'form': form})

@never_cache

def logout_view(request):

    logout(request)

    return redirect('login')

import smtplib

import logging

from django.contrib.auth.views import PasswordResetView

logger = logging.getLogger(__name__)

class CustomPasswordResetView(PasswordResetView):

    def form_valid(self, form):

        try:

            return super().form_valid(form)

        except smtplib.SMTPException as e:

            logger.error(f"Erro crítico de SMTP: {e}")

            messages.error(self.request, "Ocorreu um erro ao tentar enviar o e-mail. O servidor de correio recusou a conexão. Tente novamente mais tarde ou contate o administrador.")

            return self.render_to_response(self.get_context_data(form=form))

        except Exception as e:

            logger.error(f"Erro desconhecido ao enviar e-mail: {e}")

            messages.error(self.request, "Falha interna ao processar a recuperação de senha.")

            return self.render_to_response(self.get_context_data(form=form))

@login_required

def alterar_senha(request):

    pass

    if request.method == 'POST':

        nova_senha = request.POST.get('nova_senha', '')

        confirmar_senha = request.POST.get('confirmar_senha', '')

        if nova_senha != confirmar_senha:

            messages.error(request, "As senhas não coincidem.")

        else:
            try:
                validate_password(nova_senha, request.user)
                request.user.set_password(nova_senha)
                request.user.save()
                update_session_auth_hash(request, request.user)
                messages.success(request, "Senha alterada com sucesso!")
            except ValidationError as e:
                for error in e.messages:
                    messages.error(request, error)
                return redirect('alterar_senha')

            if getattr(request.user, 'tipo_usuario', '') == 'morador':

                return redirect('morador_home')

            if getattr(request.user, 'tipo_usuario', '') == 'sindico':

                return redirect('sindico_home')

            return redirect('home')

    tipo = getattr(request.user, 'tipo_usuario', '')

    if tipo == 'morador':

        from .views_morador import morador_context

        context = morador_context(request, {}, active_page='perfil')

        return render(request, 'morador/alterar_senha.html', context)

    elif tipo == 'sindico':

        from .views_sindico import sindico_context

        context = sindico_context(request, {}, active_page='perfil')

        return render(request, 'sindico/alterar_senha.html', context)

    return render(request, 'alterar_senha.html')

@ensure_csrf_cookie

def cadastro_morador(request, codigo_convite):

    pass

    from .models import Condominio, Morador

    from django.contrib.auth import get_user_model

    UserModel = get_user_model()

    condominio = get_object_or_404(Condominio, codigo_convite=codigo_convite, ativo=True)

    request.session['condominio_convite_id'] = condominio.id

    form_data = {}

    if request.method == 'POST':

        nome = request.POST.get('nome', '').strip()

        bloco = request.POST.get('bloco', '').strip()

        apartamento = request.POST.get('apartamento', '').strip()

        telefone = request.POST.get('telefone', '').strip()

        email = request.POST.get('email', '').strip()

        username = request.POST.get('username', '').strip()

        password = request.POST.get('password', '')

        password2 = request.POST.get('password2', '')

        form_data = {

            'nome': nome, 'bloco': bloco, 'apartamento': apartamento,

            'telefone': telefone, 'email': email, 'username': username

        }

        if not nome or not apartamento or not username or not password:

            messages.error(request, "Preencha todos os campos obrigatórios.")

        elif len(password) < 6:

            messages.error(request, "A senha deve ter pelo menos 6 caracteres.")

        elif password != password2:

            messages.error(request, "As senhas não coincidem.")

        elif UserModel.objects.filter(username=username).exists():

            messages.error(request, f"O usuário '{username}' já está em uso. Escolha outro.")

        elif Morador.objects.filter(condominio=condominio, bloco=bloco, apartamento=apartamento).exists():

            messages.error(request, f"Já existe um morador cadastrado no Bloco {bloco} Apto {apartamento}.")

        else:

            user_obj = UserModel.objects.create_user(

                username=username,

                password=password,

                first_name=nome.split()[0] if nome else '',

                email=email,

                tipo_usuario='morador'

            )

            user_obj.condominios.add(condominio)

            Morador.objects.create(

                condominio=condominio,

                nome=nome,

                bloco=bloco,

                apartamento=apartamento,

                telefone=telefone,

                email=email,

                usuario=user_obj,

                status_aprovacao='AGUARDANDO'

            )

            from portaria.views_morador import notificar_sindicos_do_condominio

            notificar_sindicos_do_condominio(

                condominio=condominio,

                tipo='geral',

                titulo='Novo cadastro de Morador',

                mensagem=f"{nome} ({bloco}-{apartamento}) cadastrou-se e aguarda sua aprovação.",

                link='/sindico/moradores/'

            )

            messages.success(request, f"Conta criada com sucesso! Você poderá acessar o portal assim que o síndico aprovar.")

            return redirect('login')

    return render(request, 'cadastro_morador.html', {

        'condominio': condominio,

        'condominio_logo_disponivel': condominio_logo_disponivel(condominio),

        'form_data': form_data

    })

from django.http import JsonResponse

@login_required

def api_stats(request):

    pass

    if not (request.user.is_staff or is_porteiro(request.user)):

        return JsonResponse({'error': 'Não autorizado'}, status=403)

    cond = get_condominio_porteiro(request)

    if not cond:

        return JsonResponse({

            'visitantes_no_local': 0,

            'encomendas_pendentes': 0,

            'solicitacoes_pendentes': 0,

        })

    return JsonResponse({

        'visitantes_no_local': Visitante.objects.filter(horario_saida__isnull=True, condominio=cond).count(),

        'encomendas_pendentes': Encomenda.objects.filter(entregue=False, condominio=cond).count(),

        'solicitacoes_pendentes': Solicitacao.objects.filter(status='PENDENTE', condominio=cond).count(),

    })

@login_required

def home(request):

    if request.user.is_superuser:

        return redirect('admin:index')

    if request.user.is_staff:

        pass

    elif getattr(request.user, 'tipo_usuario', '') == 'morador':

        if not hasattr(request.user, 'morador') or not getattr(request.user, 'morador'):

            return redirect('completar_cadastro')

        return redirect('morador_home')

    if getattr(request.user, 'tipo_usuario', '') == 'sindico':

        return redirect('sindico_home')

    if not is_porteiro(request.user):

        messages.error(request, "Você não tem permissão para acessar a portaria.")

        from django.contrib.auth import logout

        logout(request)

        return redirect('login')

    if request.method == 'POST' and 'nome_completo' in request.POST:

        registrar_visitante(request)

        return redirect('home')

    cond = get_condominio_porteiro(request)

    query = request.GET.get('busca')

    if cond:

        visitantes_all = Visitante.objects.select_related('morador_responsavel').filter(condominio=cond).order_by('-horario_chegada')

    else:

        visitantes_all = Visitante.objects.none()

    if query:

        visitantes_all = visitantes_all.filter(Q(nome_completo__icontains=query) | Q(cpf__icontains=query))

    paginator = Paginator(visitantes_all, 5) 

    page_number = request.GET.get('page')

    page_obj = paginator.get_page(page_number)

    hoje = localdate()

    base_visitantes = Visitante.objects.filter(condominio=cond) if cond else Visitante.objects.none()

    base_encomendas = Encomenda.objects.filter(condominio=cond) if cond else Encomenda.objects.none()

    base_solicitacoes = Solicitacao.objects.filter(condominio=cond) if cond else Solicitacao.objects.none()

    visitantes_hoje_total = base_visitantes.filter(horario_chegada__date=hoje).count()

    visitantes_no_local_count = base_visitantes.filter(horario_saida__isnull=True).count()

    encomendas_pendentes_count = base_encomendas.filter(entregue=False).count()

    solicitacoes_pendentes_count = base_solicitacoes.filter(status='PENDENTE').count()

    base_reservas = Reserva.objects.filter(area__condominio=cond) if cond else Reserva.objects.none()

    reservas_hoje_count = base_reservas.filter(data=hoje, status='APROVADA').count()

    inicio_semana = hoje - datetime.timedelta(days=hoje.weekday())

    fim_semana = inicio_semana + datetime.timedelta(days=6)

    lista_reservas_semana = base_reservas.filter(status='APROVADA')

    if query:
        q_filter = Q(morador__nome__icontains=query) | Q(area__nome__icontains=query)
        import datetime as dt_module
        try:
            parsed_date = dt_module.datetime.strptime(query.strip(), '%d/%m/%Y').date()
            q_filter |= Q(data=parsed_date)
        except ValueError:
            pass
        try:
            parsed_date2 = dt_module.datetime.strptime(query.strip(), '%Y-%m-%d').date()
            q_filter |= Q(data=parsed_date2)
        except ValueError:
            pass
        lista_reservas_semana = lista_reservas_semana.filter(q_filter)
    else:
        lista_reservas_semana = lista_reservas_semana.filter(
            data__gte=inicio_semana,
            data__lte=fim_semana
        )

    lista_reservas_semana = lista_reservas_semana.select_related('area', 'morador').order_by('data', 'horario_inicio')

    lista_encomendas = base_encomendas.filter(entregue=False).select_related('morador').order_by('-data_chegada')

    lista_solicitacoes = base_solicitacoes.select_related('morador').order_by('-data_criacao')[:50]

    todos_moradores = Morador.objects.filter(condominio=cond).order_by('bloco', 'apartamento') if cond else Morador.objects.none()

    context = {

        'lista_visitantes': page_obj, 

        'visitantes_hoje_total': visitantes_hoje_total,

        'visitantes_no_local': visitantes_no_local_count,

        'encomendas_pendentes': encomendas_pendentes_count,

        'solicitacoes_pendentes': solicitacoes_pendentes_count,

        'lista_encomendas': lista_encomendas,

        'lista_solicitacoes': lista_solicitacoes,

        'todos_moradores': todos_moradores,

        'query_busca': query,

        'aba_ativa': request.GET.get('aba', 'visitantes'),

        'condominio_atual': cond,

        'reservas_hoje': reservas_hoje_count,

        'lista_reservas_semana': lista_reservas_semana,

    }

    return render(request, 'index.html', context)

@login_required

def liberar_acesso_reserva(request, reserva_id):

    if not is_porteiro(request.user):

        messages.error(request, "Sem permissão.")

        return redirect('login')

    cond = get_condominio_porteiro(request)

    if not cond:

        messages.error(request, "Condomínio ativo não identificado.")

        return redirect('home')

    reserva = get_object_or_404(Reserva, id=reserva_id, area__condominio=cond)

    if request.method == 'POST':

        nome = request.POST.get('nome_liberado', '').strip()

        if not nome:

            messages.error(request, "O nome completo é obrigatório.")

            return redirect('/?aba=reservas')

        reserva.acesso_liberado = True

        reserva.nome_liberado = nome

        reserva.bloco_apto_liberado = request.POST.get('bloco_apto_liberado', '').strip()

        reserva.documento_liberado = request.POST.get('documento_liberado', '').strip()

        reserva.data_liberacao = timezone.now()

        reserva.save()

        messages.success(request, f"Acesso liberado com sucesso para {nome} — {reserva.area.nome} ({reserva.data.strftime('%d/%m/%Y')}).")

    return redirect('/?aba=reservas')

@login_required

def mensagens_portaria(request):

    pass

    if not is_porteiro(request.user):

        messages.error(request, "Sem permissão.")

        return redirect('login')

    cond = get_condominio_porteiro(request)

    if not cond:

        messages.error(request, "Condomínio ativo não identificado.")

        return redirect('home')

    if request.method == 'POST':

        dest_id = request.POST.get('destinatario')

        conteudo = request.POST.get('conteudo')

        resposta_a_id = request.POST.get('resposta_a')

        if dest_id and conteudo:

            from django.contrib.auth import get_user_model

            User = get_user_model()

            destinatario = User.objects.filter(
                Q(condominios=cond)
                | Q(morador__condominio=cond)
                | Q(sindico__condominio=cond)
                | Q(porteiro_perfil__condominio=cond)
                | Q(zelador_perfil__condominio=cond),
                id=dest_id,
            ).exclude(id=request.user.id).distinct().first()
            if not destinatario:
                messages.error(request, "Destinatário inválido para o condomínio ativo.")
                return redirect('mensagens_portaria')

            reply_to = None
            if resposta_a_id:
                reply_to = Mensagem.objects.filter(
                    id=resposta_a_id,
                    condominio=cond,
                ).filter(
                    Q(remetente=request.user) | Q(destinatario=request.user)
                ).first()
                if not reply_to:
                    messages.error(request, "Mensagem de referência inválida.")
                    return redirect('mensagens_portaria')

            Mensagem.objects.create(

                condominio=cond,

                remetente=request.user,

                destinatario=destinatario,

                conteudo=conteudo,

                resposta_a=reply_to

            )

            if destinatario.is_active and destinatario.pk != request.user.pk:

                tipo_dest = getattr(destinatario, 'tipo_usuario', '')

                if tipo_dest == 'sindico':

                    link_msg = '/sindico/mensagens/'

                    tag_msg = f'msg-sindico-u{request.user.id}'

                elif tipo_dest == 'zelador':

                    link_msg = '/zelador/'

                    tag_msg = f'msg-zelador-u{request.user.id}'

                else:

                    link_msg = '/morador/mensagens/'

                    tag_msg = f'msg-morador-u{request.user.id}'

                disparar_push_individual(

                    destinatario,

                    titulo='Nova Mensagem da Portaria',

                    mensagem=conteudo[:100],

                    link=link_msg,

                    condominio=cond,

                    icon=obter_icone_push_condominio(cond),

                    tag=tag_msg,

                )

            messages.success(request, "Mensagem enviada.")

            return redirect('mensagens_portaria')

    nao_lidas_qs = Mensagem.objects.filter(
        condominio=cond, destinatario=request.user, lida=False
    ).values('remetente').annotate(total=Count('id'))
    nao_lidas_por_contato = {item['remetente']: item['total'] for item in nao_lidas_qs}

    Mensagem.objects.filter(condominio=cond, destinatario=request.user, lida=False).update(lida=True)

    mensagens = Mensagem.objects.filter(

        Q(remetente=request.user) | Q(destinatario=request.user),

        condominio=cond

    ).select_related('remetente', 'destinatario', 'resposta_a').order_by('data_envio')

    moradores = Morador.objects.filter(condominio=cond).select_related('usuario')

    sindicos = Sindico.objects.filter(condominio=cond).select_related('usuario')

    destinatarios = []

    for m in moradores:

        if m.usuario: destinatarios.append(m.usuario)

    for s in sindicos:

        if s.usuario: destinatarios.append(s.usuario)

    conversas = {}

    for msg in mensagens:

        other_user = msg.destinatario if msg.remetente == request.user else msg.remetente

        if other_user not in conversas:

            conversas[other_user] = []

        conversas[other_user].append(msg)

    for contato in conversas:
        contato.nao_lidas_count = nao_lidas_por_contato.get(contato.id, 0)

    conversas = dict(sorted(conversas.items(), key=lambda x: x[0].nao_lidas_count, reverse=True))

    context = {

        'aba_ativa': 'mensagens',

        'conversas': conversas,

        'destinatarios': destinatarios,

    }

    return render(request, 'mensagens_portaria.html', context)

@login_required

def registrar_visitante(request):

    if not is_portaria_ou_gestao(request.user):

        messages.error(request, "Sem permissão.")

        return redirect('home')

    if request.method == 'POST':

        morador_id = request.POST.get('morador_responsavel')

        cond = get_condominio_porteiro(request)

        if not cond:

            messages.error(request, "Condomínio ativo não identificado.")

            return redirect('home')

        morador = get_object_or_404(Morador, id=morador_id, condominio=cond) if morador_id else None

        condominio_registro = cond

        visitante = Visitante.objects.create(

            condominio=condominio_registro,

            nome_completo=request.POST.get('nome_completo'),

            cpf=request.POST.get('cpf'),

            data_nascimento=request.POST.get('data_nascimento') or None,

            placa_veiculo=request.POST.get('placa_veiculo'),

            morador_responsavel=morador,

            quem_autorizou=request.POST.get('quem_autorizou'),

            observacoes=request.POST.get('observacoes'),

            registrado_por=request.user

        )

        if morador and morador.usuario:

            nome_visitante = request.POST.get('nome_completo')

            disparar_push_individual(

                morador.usuario,

                '🔔 Visitante na Portaria',

                f'O visitante {nome_visitante} acabou de ser registrado.',

                f'/morador/?visitante_id={visitante.id}',

                condominio=cond,

            )

        messages.success(request, "Visitante registrado!")

    return redirect('home')

@login_required

def registrar_saida(request, id_visitante):

    if not is_portaria_ou_gestao(request.user):

        messages.error(request, "Sem permissão.")

        return redirect('home')

    cond = get_condominio_porteiro(request)

    if not cond:

        messages.error(request, "Condomínio ativo não identificado.")

        return redirect('home')

    visitante = get_object_or_404(Visitante, id=id_visitante, condominio=cond)

    visitante.horario_saida = timezone.now()

    visitante.save()

    messages.info(request, "Saída registrada.")

    page = request.GET.get('page', '')

    busca = request.GET.get('busca', '')

    params = []

    if page:

        params.append(f'page={page}')

    if busca:

        params.append(f'busca={busca}')

    url = '/' + ('?' + '&'.join(params) if params else '')

    return redirect(url)

@login_required

def registrar_encomenda(request):

    if not is_portaria_ou_gestao(request.user):

        messages.error(request, "Sem permissão.")

        return redirect('home')

    if request.method == 'POST':

        morador_id = request.POST.get('morador_encomenda')

        if morador_id:

            cond = get_condominio_porteiro(request)

            if not cond:

                messages.error(request, "Condomínio ativo não identificado.")

                return redirect('/?aba=encomendas')

            morador = get_object_or_404(Morador, id=morador_id, condominio=cond)

            Encomenda.objects.create(

                condominio=cond,

                morador=morador,

                volume=request.POST.get('volume'),

                destinatario_alternativo=request.POST.get('destinatario_alternativo'),

                porteiro_cadastro=request.user

            )

            if morador.usuario:

                volume = request.POST.get('volume', 'pacote')

                disparar_push_individual(

                    morador.usuario,

                    '📦 Nova Encomenda',

                    f'Uma nova encomenda ({volume}) chegou na portaria.',

                    '/morador/encomendas/',

                    condominio=cond,

                )

            messages.success(request, "Encomenda registrada!")

        else:

            messages.error(request, "Selecione um morador.")

    return redirect('/?aba=encomendas')

@login_required

def confirmar_entrega(request, id_encomenda):

    if not is_portaria_ou_gestao(request.user):

        messages.error(request, "Sem permissão.")

        return redirect('home')

    if request.method == 'POST':

        cond = get_condominio_porteiro(request)

        if not cond:

            messages.error(request, "Condomínio ativo não identificado.")

            return redirect('/?aba=encomendas')

        enc = get_object_or_404(Encomenda, id=id_encomenda, condominio=cond)

        enc.entregue = True

        enc.data_entrega = timezone.now()

        enc.quem_retirou = request.POST.get('nome_retirada')

        enc.documento_retirada = request.POST.get('documento_retirada')

        enc.porteiro_entrega = request.user

        enc.save()

        messages.success(request, "Encomenda entregue!")

    return redirect('/?aba=encomendas')

@login_required

def marcar_notificado(request, id_encomenda):

    if not is_portaria_ou_gestao(request.user):

        messages.error(request, "Sem permissão.")

        return redirect('home')

    cond = get_condominio_porteiro(request)

    if not cond:

        messages.error(request, "Condomínio ativo não identificado.")

        return redirect('/?aba=encomendas')

    enc = get_object_or_404(Encomenda, id=id_encomenda, condominio=cond)

    enc.notificado = True

    enc.save()

    return redirect('/?aba=encomendas')

@login_required

def historico_encomendas(request):

    if not is_portaria_ou_gestao(request.user):

        messages.error(request, "Sem permissão.")

        return redirect('home')

    cond = get_condominio_porteiro(request)

    if cond:

        encomendas_list = Encomenda.objects.filter(entregue=True, condominio=cond).order_by('-data_entrega')

    else:

        encomendas_list = Encomenda.objects.none()

    busca = request.GET.get('busca')

    if busca:

        encomendas_list = encomendas_list.filter(

            Q(morador__nome__icontains=busca) | 

            Q(morador__apartamento__icontains=busca) |

            Q(quem_retirou__icontains=busca) |

            Q(volume__icontains=busca)

        )

    data_inicio = request.GET.get('data_inicio')

    data_fim = request.GET.get('data_fim')

    if data_inicio and data_fim:

        from datetime import datetime, timedelta

        try:

            dt_i = datetime.strptime(data_inicio, "%Y-%m-%d")

            dt_f = datetime.strptime(data_fim, "%Y-%m-%d") + timedelta(days=1)

            encomendas_list = encomendas_list.filter(data_entrega__range=(dt_i, dt_f))

        except ValueError:

            pass

    paginator = Paginator(encomendas_list, 20)

    page_number = request.GET.get('page')

    page_obj = paginator.get_page(page_number)

    context = {

        'encomendas': page_obj,

        'busca': busca,

        'data_inicio': data_inicio,

        'data_fim': data_fim

    }

    return render(request, 'historico_encomendas.html', context)

@login_required

def registrar_solicitacao(request):

    if not is_portaria_ou_gestao(request.user):

        messages.error(request, "Sem permissão.")

        return redirect('home')

    if request.method == 'POST':

        morador_id = request.POST.get('morador_solicitacao')

        cond = get_condominio_porteiro(request)

        if not cond:

            messages.error(request, "Condomínio ativo não identificado.")

            return redirect('/?aba=solicitacoes')

        morador = get_object_or_404(Morador, id=morador_id, condominio=cond) if morador_id else None

        solicitacao = Solicitacao.objects.create(

            condominio=cond,

            tipo=request.POST.get('tipo'),

            descricao=request.POST.get('descricao'),

            morador=morador,

            criado_por=request.user

        )

        if cond:

            sindicos = Sindico.objects.filter(condominio=cond)

            notificacoes = [

                Notificacao(

                    usuario=s.usuario,

                    tipo='solicitacao',

                    mensagem=f'Porteiro {request.user.get_full_name() or request.user.username}: solicitação #{solicitacao.id}',

                    link='/sindico/solicitacoes/'

                ) for s in sindicos if s.usuario

            ]

            Notificacao.objects.bulk_create(notificacoes)

        if morador and morador.usuario:

            descricao = request.POST.get('descricao', '')

            disparar_push_individual(

                morador.usuario,

                '⚠️ Aviso da Portaria',

                descricao[:50],

                '/morador/solicitacoes/',

                condominio=cond,

            )

        messages.success(request, "Solicitação registrada!")

    return redirect('/?aba=solicitacoes')

@login_required

def historico_solicitacoes(request):

    if not is_portaria_ou_gestao(request.user):

        messages.error(request, "Sem permissão.")

        return redirect('home')

    cond = get_condominio_porteiro(request)

    if cond:
        solicitacoes_qs = Solicitacao.objects.select_related('morador', 'criado_por').filter(condominio=cond).order_by('-data_criacao')
        reservas_qs = Reserva.objects.select_related('morador', 'area').filter(area__condominio=cond).order_by('-data_criacao')
    else:
        solicitacoes_qs = Solicitacao.objects.none()
        reservas_qs = Reserva.objects.none()

    solicitacoes_qs = solicitacoes_qs.exclude(tipo='RECLAMACAO', criado_por__tipo_usuario='morador')

    busca = request.GET.get('busca')
    if busca:
        solicitacoes_qs = solicitacoes_qs.filter(
            Q(descricao__icontains=busca) | 
            Q(morador__nome__icontains=busca)
        )
        reservas_qs = reservas_qs.filter(
            Q(area__nome__icontains=busca) | 
            Q(morador__nome__icontains=busca) |
            Q(observacoes__icontains=busca)
        )

    tipo_filtro = request.GET.get('tipo')
    if tipo_filtro:
        if tipo_filtro == 'RESERVA':
            solicitacoes_qs = Solicitacao.objects.none()
        else:
            solicitacoes_qs = solicitacoes_qs.filter(tipo=tipo_filtro)
            reservas_qs = Reserva.objects.none()

    status_filtro = request.GET.get('status')
    if status_filtro:
        solicitacoes_qs = solicitacoes_qs.filter(status=status_filtro)
        if status_filtro == 'EM_ANDAMENTO':
            reservas_qs = Reserva.objects.none()
        elif status_filtro == 'CONCLUIDO':
            reservas_qs = reservas_qs.filter(status='APROVADA')
        else:
            reservas_qs = reservas_qs.filter(status=status_filtro)

    data_inicio = request.GET.get('data_inicio')
    data_fim = request.GET.get('data_fim')
    if data_inicio and data_fim:
        from datetime import datetime, timedelta
        try:
            dt_i = datetime.strptime(data_inicio, "%Y-%m-%d")
            dt_f = datetime.strptime(data_fim, "%Y-%m-%d") + timedelta(days=1)
            solicitacoes_qs = solicitacoes_qs.filter(data_criacao__range=(dt_i, dt_f))
            reservas_qs = reservas_qs.filter(data_criacao__range=(dt_i, dt_f))
        except ValueError:
            pass

    combined_list = []
    for sol in solicitacoes_qs:
        combined_list.append(sol)

    for res in reservas_qs:
        setattr(res, 'get_tipo_display', lambda: "📅 Reserva")
        res.descricao = f"Reserva: {res.area.nome} - {res.data.strftime('%d/%m/%Y')} {res.horario_inicio.strftime('%H:%M')} às {res.horario_fim.strftime('%H:%M')}"
        if res.observacoes:
            res.descricao += f" | Obs: {res.observacoes}"

        if res.status == 'APROVADA':
            res.status = 'CONCLUIDO'
        elif res.status in ['CANCELADA', 'RECUSADA']:
            res.status = 'CANCELADO'

        res.criado_por = None
        res.data_conclusao = res.data_liberacao
        combined_list.append(res)

    combined_list.sort(key=lambda x: x.data_criacao, reverse=True)

    paginator = Paginator(combined_list, 20)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'solicitacoes': page_obj,
        'busca': busca,
        'tipo_filtro': tipo_filtro,
        'status_filtro': status_filtro,
        'data_inicio': data_inicio,
        'data_fim': data_fim
    }
    return render(request, 'historico_solicitacoes.html', context)

@login_required

def exportar_relatorio(request):

    if not is_portaria_ou_gestao(request.user):

        return HttpResponse("Sem permissão.", status=403)

    cond = get_condominio_porteiro(request)

    if not cond:

        return HttpResponse("Condomínio ativo não identificado.", status=403)

    data_inicio = request.GET.get('data_inicio')

    data_fim = request.GET.get('data_fim')

    visitantes = Visitante.objects.filter(condominio=cond).order_by('-horario_chegada')

    if data_inicio and data_fim:

        from datetime import datetime, timedelta

        try:

            dt_i = datetime.strptime(data_inicio, "%Y-%m-%d")

            dt_f = datetime.strptime(data_fim, "%Y-%m-%d") + timedelta(days=1)

            visitantes = visitantes.filter(horario_chegada__range=(dt_i, dt_f))

        except ValueError:

            pass

    context = {

        'titulo': 'Relatório de Acesso (Visitantes)',

        'visitantes': visitantes,

        'user': request.user,

        'tipo_relatorio': 'visitantes'

    }

    return _gerar_pdf(request, 'relatorio_pdf.html', context, 'relatorio_acesso.pdf')

@login_required

def exportar_relatorio_encomendas(request):

    if not is_portaria_ou_gestao(request.user):

        return HttpResponse("Sem permissão.", status=403)

    cond = get_condominio_porteiro(request)

    if not cond:

        return HttpResponse("Condomínio ativo não identificado.", status=403)

    data_inicio = request.GET.get('data_inicio')

    data_fim = request.GET.get('data_fim')

    encomendas = Encomenda.objects.filter(condominio=cond).order_by('-data_chegada')

    if data_inicio and data_fim:

        from datetime import datetime, timedelta

        try:

            dt_i = datetime.strptime(data_inicio, "%Y-%m-%d")

            dt_f = datetime.strptime(data_fim, "%Y-%m-%d") + timedelta(days=1)

            encomendas = encomendas.filter(data_chegada__range=(dt_i, dt_f))

        except ValueError:

            pass

    context = {

        'titulo': 'Relatório Geral de Encomendas',

        'encomendas': encomendas,

        'user': request.user,

        'tipo_relatorio': 'encomendas'

    }

    return _gerar_pdf(request, 'relatorio_pdf.html', context, 'relatorio_encomendas.pdf')

@login_required

def exportar_relatorio_solicitacoes(request):
    if not is_portaria_ou_gestao(request.user):
        return HttpResponse("Sem permissão.", status=403)

    data_inicio = request.GET.get('data_inicio')
    data_fim = request.GET.get('data_fim')
    tipo = request.GET.get('tipo_filtro')
    cond = get_condominio_porteiro(request)
    if not cond:
        return HttpResponse("Condomínio ativo não identificado.", status=403)

    solicitacoes_qs = Solicitacao.objects.select_related('morador', 'criado_por').filter(condominio=cond).order_by('-data_criacao')

    solicitacoes_qs = solicitacoes_qs.exclude(tipo='RECLAMACAO', criado_por__tipo_usuario='morador')

    reservas_qs = Reserva.objects.select_related('morador', 'area').filter(area__condominio=cond).order_by('-data_criacao')

    if data_inicio and data_fim:
        from datetime import datetime, timedelta
        try:
            dt_i = datetime.strptime(data_inicio, "%Y-%m-%d")
            dt_f = datetime.strptime(data_fim, "%Y-%m-%d") + timedelta(days=1)
            solicitacoes_qs = solicitacoes_qs.filter(data_criacao__range=(dt_i, dt_f))
            reservas_qs = reservas_qs.filter(data_criacao__range=(dt_i, dt_f))
        except ValueError:
            pass

    if tipo:
        if tipo == 'RESERVA':
            solicitacoes_qs = Solicitacao.objects.none()
        else:
            solicitacoes_qs = solicitacoes_qs.filter(tipo=tipo)
            reservas_qs = Reserva.objects.none()

    combined_list = []
    for sol in solicitacoes_qs:
        combined_list.append(sol)

    for res in reservas_qs:
        setattr(res, 'get_tipo_display', lambda: "📅 Reserva")
        res.descricao = f"Reserva: {res.area.nome} - {res.data.strftime('%d/%m/%Y')} {res.horario_inicio.strftime('%H:%M')} às {res.horario_fim.strftime('%H:%M')}"
        if res.observacoes:
            res.descricao += f" | Obs: {res.observacoes}"

        if res.status == 'APROVADA':
            res.status = 'CONCLUIDO'
        elif res.status in ['CANCELADA', 'RECUSADA']:
            res.status = 'CANCELADO'

        res.criado_por = None
        res.data_conclusao = res.data_liberacao
        combined_list.append(res)

    combined_list.sort(key=lambda x: x.data_criacao, reverse=True)

    context = {
        'titulo': 'Relatório de Ocorrências e Solicitações',
        'solicitacoes': combined_list,
        'user': request.user,
        'tipo_relatorio': 'solicitacoes'
    }
    return _gerar_pdf(request, 'relatorio_pdf.html', context, 'relatorio_ocorrencias.pdf')

import json

@login_required

def api_moradores_offline(request):

    pass

    if not is_portaria_ou_gestao(request.user):

        return JsonResponse({'error': 'Não autorizado'}, status=403)

    cond = get_condominio_porteiro(request)

    if cond:

        qs = Morador.objects.filter(condominio=cond).order_by('bloco', 'apartamento')

    else:

        qs = Morador.objects.none()

    moradores = qs.values('id', 'nome', 'bloco', 'apartamento', 'telefone')

    return JsonResponse({'moradores': list(moradores), 'porteiro': request.user.username})

@csrf_exempt

@login_required

def api_sync_offline(request):

    pass

    if not is_portaria_ou_gestao(request.user):

        return JsonResponse({'error': 'Não autorizado'}, status=403)

    if request.method != 'POST':

        return JsonResponse({'error': 'Método não permitido'}, status=405)

    try:

        data = json.loads(request.body)

    except json.JSONDecodeError:

        return JsonResponse({'error': 'JSON inválido'}, status=400)

    resultados = {'visitantes_criados': 0, 'encomendas_criadas': 0, 'solicitacoes_criadas': 0, 'erros': []}

    cond = get_condominio_porteiro(request)

    if not cond:

        return JsonResponse({'error': 'Condomínio ativo não identificado.'}, status=403)

    for i, v in enumerate(data.get('visitantes', [])):

        try:

            morador = None

            if v.get('morador_id'):

                morador = get_object_or_404(Morador, id=v['morador_id'], condominio=cond)

            condominio_reg = cond

            Visitante.objects.create(

                condominio=condominio_reg,

                nome_completo=v.get('nome_completo', 'Sem nome'),

                cpf=v.get('cpf', ''),

                data_nascimento=v.get('data_nascimento') or None,

                placa_veiculo=v.get('placa_veiculo', ''),

                morador_responsavel=morador,

                quem_autorizou=v.get('quem_autorizou', ''),

                observacoes=v.get('observacoes', '') + ' [Registrado offline]',

                registrado_por=request.user

            )

            resultados['visitantes_criados'] += 1

        except Exception as e:

            resultados['erros'].append(f'Visitante #{i+1}: {str(e)}')

    for i, e in enumerate(data.get('encomendas', [])):

        try:

            morador = get_object_or_404(Morador, id=e['morador_id'], condominio=cond)

            condominio_reg = cond

            Encomenda.objects.create(

                condominio=condominio_reg,

                morador=morador,

                volume=e.get('volume', 'Sem descrição'),

                destinatario_alternativo=e.get('destinatario_alternativo', ''),

                porteiro_cadastro=request.user

            )

            resultados['encomendas_criadas'] += 1

        except Exception as ex:

            resultados['erros'].append(f'Encomenda #{i+1}: {str(ex)}')

    for i, s in enumerate(data.get('solicitacoes', [])):

        try:

            morador = None

            if s.get('morador_id'):

                morador = get_object_or_404(Morador, id=s['morador_id'], condominio=cond)

            solicitacao = Solicitacao.objects.create(

                condominio=cond,

                tipo=s.get('tipo', 'OUTRO'),

                descricao=s.get('descricao', '') + ' [Registrado offline]',

                morador=morador,

                criado_por=request.user

            )

            solicitacao_cond = solicitacao.condominio

            if solicitacao_cond:

                sindicos = Sindico.objects.filter(condominio=solicitacao_cond)

                notificacoes = [

                    Notificacao(

                        usuario=sind.usuario,

                        tipo='solicitacao',

                        mensagem=f'Porteiro {request.user.get_full_name() or request.user.username}: solicitação #{solicitacao.id} [offline]',

                        link='/sindico/solicitacoes/'

                    ) for sind in sindicos if sind.usuario

                ]

                Notificacao.objects.bulk_create(notificacoes)

            resultados['solicitacoes_criadas'] += 1

        except Exception as ex:

            resultados['erros'].append(f'Solicitação #{i+1}: {str(ex)}')

    resultados['ok'] = len(resultados['erros']) == 0

    resultados['porteiro'] = request.user.username

    return JsonResponse(resultados)

@login_required

def trocar_condominio(request, condominio_id):

    pass

    if request.user.condominios.filter(id=condominio_id).exists() or request.user.is_superuser:

        request.session['condominio_ativo_id'] = condominio_id

        messages.success(request, 'Condomínio alterado com sucesso.')

    else:

        messages.error(request, 'Você não tem acesso a este condomínio.')

    return redirect(request.META.get('HTTP_REFERER', '/'))

from django.views.decorators.csrf import csrf_exempt

from portaria.models import PushSubscription

import json

from django.http import JsonResponse

@login_required
@require_POST
def salvar_inscricao_push(request):

    if request.user.is_authenticated and request.method == 'POST':

        try:

            data = json.loads(request.body)

            endpoint = (data.get('endpoint') or '').strip()

            keys = data.get('keys') or {}

            p256dh = (keys.get('p256dh') or '').strip()

            auth = (keys.get('auth') or '').strip()

            if endpoint and p256dh and auth:

                with transaction.atomic():

                    # Impede vazamento em dispositivos compartilhados removendo mesmo endpoint de outros usuários
                    PushSubscription.objects.filter(endpoint=endpoint).exclude(usuario=request.user).delete()

                    # Deduplica eventuais registros repetidos para (usuario, endpoint) sem MultipleObjectsReturned
                    existentes = list(
                        PushSubscription.objects.filter(
                            usuario=request.user, endpoint=endpoint
                        ).order_by('id')
                    )

                    if existentes:

                        principal = existentes[0]

                        principal.p256dh = p256dh

                        principal.auth = auth

                        principal.save(update_fields=['p256dh', 'auth'])

                        if len(existentes) > 1:

                            PushSubscription.objects.filter(
                                id__in=[item.id for item in existentes[1:]]
                            ).delete()

                    else:

                        PushSubscription.objects.create(
                            usuario=request.user,
                            endpoint=endpoint,
                            p256dh=p256dh,
                            auth=auth,
                        )

                    request.user.receber_push = True

                    request.user.save(update_fields=['receber_push'])

                return JsonResponse({'status': 'ok'})

            return JsonResponse({'status': 'error', 'mensagem': 'Dados de inscrição push incompletos.'}, status=400)

        except json.JSONDecodeError:

            return JsonResponse({'status': 'error', 'mensagem': 'Payload JSON inválido.'}, status=400)

        except Exception:

            logger.exception("Erro inesperado ao salvar inscrição WebPush para %s", request.user.username)

            return JsonResponse({'status': 'error', 'mensagem': 'Erro interno ao salvar inscrição push.'}, status=500)

    return JsonResponse({'status': 'error'}, status=400)


@login_required
@require_POST
def testar_push(request):
    """
    Dispara uma notificação WebPush de teste síncrona apenas para o usuário logado
    (ou para um endpoint específico pertencente ao próprio usuário), com proteção CSRF padrão.
    """
    endpoint = None
    if request.body:
        try:
            data = json.loads(request.body)
            if isinstance(data, dict):
                endpoint = (data.get('endpoint') or '').strip() or None
        except json.JSONDecodeError:
            return JsonResponse({'ok': False, 'enviadas': 0, 'mensagem': 'Payload JSON inválido.'}, status=400)

    link_destino = '/'
    tipo = getattr(request.user, 'tipo_usuario', '')
    if tipo == 'sindico':
        link_destino = '/sindico/painel/'
    elif tipo == 'morador':
        link_destino = '/morador/'
    elif tipo == 'zelador':
        link_destino = '/zelador/'

    resultado = enviar_push_teste_usuario(request.user, endpoint=endpoint, link=link_destino)
    return JsonResponse(
        {
            'ok': resultado['ok'],
            'enviadas': resultado['enviadas'],
            'mensagem': resultado['mensagem'],
        },
        status=resultado['status_code'],
    )

@login_required
@require_POST
def remover_subscricao(request):
    """
    Remove a inscrição WebPush do dispositivo atual.
    - manter_preferencia=False (padrão, desligar no perfil): desativa receber_push e remove o endpoint informado.
    - manter_preferencia=True (logout em aparelho compartilhado): remove SOMENTE a inscrição do endpoint
      informado (se não vazio), preservando receber_push e outros dispositivos do usuário intactos.
    """
    data = {}
    if request.body:
        try:
            parsed = json.loads(request.body)
            if isinstance(parsed, dict):
                data = parsed
        except json.JSONDecodeError:
            return JsonResponse({'status': 'error', 'mensagem': 'Payload JSON inválido.'}, status=400)

    endpoint = (data.get('endpoint') or '').strip()
    raw_manter = data.get('manter_preferencia', False)
    if isinstance(raw_manter, str):
        manter_preferencia = raw_manter.strip().lower() in ('true', '1', 'yes', 'on')
    else:
        manter_preferencia = bool(raw_manter)

    if endpoint:
        PushSubscription.objects.filter(usuario=request.user, endpoint=endpoint).delete()

    if not manter_preferencia:
        request.user.receber_push = False
        request.user.save(update_fields=['receber_push'])

    return JsonResponse({
        'status': 'sucesso',
        'receber_push': request.user.receber_push,
        'manter_preferencia': manter_preferencia,
        'mensagem': (
            'Dispositivo desvinculado mantendo sua preferência em outros aparelhos.'
            if manter_preferencia
            else 'Subscrição e preferências removidas.'
        ),
    })

# ----------------------------------------------------
# NOVO MÓDULO: VOTAÇÃO ONLINE / ASSEMBLEIA DIGITAL
# ----------------------------------------------------
import mimetypes
import os
from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, SuspiciousFileOperation
from django.core.signing import BadSignature
from django.db import IntegrityError, transaction
from django.http import FileResponse, Http404, HttpResponseForbidden, JsonResponse
from django.urls import reverse
from django.utils._os import safe_join
from django.utils.dateparse import parse_datetime
from .models import (
    AreaComum,
    Aviso,
    Cobranca,
    DocumentoCondominio,
    FeedbackMorador,
    Ocorrencia,
    Opcao,
    OrdemServico,
    Pauta,
    Voto,
)
from .models_zelador import LivroOcorrenciaZelador, OrdemServicoZelador
from .utils import (
    calcular_quorum_pauta,
    chave_ordenacao_unidade,
    gerar_codigo_autenticidade_ata,
    gerar_protocolo_voto,
    gerar_token_convite_reserva,
    montar_resumo_apuracao_pauta,
    morador_elegivel_pauta,
    obter_pautas_elegiveis_morador,
    obter_status_pauta,
    obter_votos_unidade_morador,
    validar_token_convite_reserva,
)
from portaria.views_sindico import get_condominio_ativo, is_sindico


def _is_zelador_user(user):
    if getattr(user, 'tipo_usuario', '') == 'zelador':
        return True
    try:
        return bool(getattr(user, 'zelador_perfil', None))
    except (ObjectDoesNotExist, AttributeError):
        return False


def _condominios_permitidos_midia(request):
    user = request.user
    cond_ids = set()
    cond_ativo = resolver_condominio_ativo(request)
    if cond_ativo:
        cond_ids.add(cond_ativo.id)

    if is_sindico(user):
        cond_ids.update(user.condominios.values_list('id', flat=True))
        try:
            sindico_perfil = getattr(user, 'sindico', None)
        except (ObjectDoesNotExist, AttributeError):
            sindico_perfil = None
        if sindico_perfil and sindico_perfil.condominio_id:
            cond_ids.add(sindico_perfil.condominio_id)

    morador_aprovado = obter_morador_aprovado(user)
    if morador_aprovado and morador_aprovado.condominio_id:
        cond_ids.add(morador_aprovado.condominio_id)

    return cond_ids


def _usuario_autorizado_para_midia(request, rel_path):
    """
    Valida no banco o vínculo multi-tenant e de perfil (menor privilégio) do arquivo
    em `rel_path`. Retorna tupla (encontrado_no_banco, autorizado).
    """
    user = request.user
    if user.is_superuser:
        return True, True

    cond_ids = _condominios_permitidos_midia(request)
    if not cond_ids:
        return True, False

    eh_sindico = is_sindico(user)
    eh_porteiro = is_porteiro(user)
    eh_zelador = _is_zelador_user(user)

    def _eh_dono_morador(morador_obj):
        return bool(morador_obj and morador_obj.usuario_id == user.id)

    encontrado = False
    prefixo = rel_path.split('/', 1)[0] if '/' in rel_path else ''
    prefixos_conhecidos = {
        'condominios', 'avisos', 'areas_comuns', 'documentos',
        'cobrancas', 'ocorrencias', 'feedbacks', 'solicitacoes',
        'os_zelador_conclusao', 'os_zelador', 'ocorrencias_zelador',
    }
    buscar_todos = prefixo not in prefixos_conhecidos

    # 1. Logo institucional do condomínio
    if buscar_todos or prefixo == 'condominios':
        conds = list(Condominio.objects.filter(logo=rel_path).values_list('id', flat=True))
        if conds:
            encontrado = True
            if any(cid in cond_ids for cid in conds):
                return True, True

    # 2. Avisos (imagem e anexo)
    if buscar_todos or prefixo == 'avisos':
        avisos_cids = list(
            Aviso.objects.filter(Q(imagem=rel_path) | Q(arquivo=rel_path)).values_list('condominio_id', flat=True)
        )
        if avisos_cids:
            encontrado = True
            if any(cid in cond_ids for cid in avisos_cids):
                return True, True

    # 3. Áreas comuns
    if buscar_todos or prefixo == 'areas_comuns':
        areas_cids = list(AreaComum.objects.filter(imagem=rel_path).values_list('condominio_id', flat=True))
        if areas_cids:
            encontrado = True
            if any(cid in cond_ids for cid in areas_cids):
                return True, True

    # 4. Central de Documentos
    if buscar_todos or prefixo == 'documentos':
        docs_cids = list(DocumentoCondominio.objects.filter(arquivo=rel_path).values_list('condominio_id', flat=True))
        if docs_cids:
            encontrado = True
            if any(cid in cond_ids for cid in docs_cids):
                return True, True

    # 5. Cobranças (boletos e comprovantes - dado financeiro/LGPD: morador titular ou síndico do condomínio)
    if buscar_todos or prefixo == 'cobrancas':
        cobrancas = list(
            Cobranca.objects.select_related('morador').filter(
                Q(arquivo_boleto=rel_path) | Q(comprovante=rel_path)
            )
        )
        if cobrancas:
            encontrado = True
            for cob in cobrancas:
                if cob.condominio_id in cond_ids and (eh_sindico or _eh_dono_morador(cob.morador)):
                    return True, True

    # 6. Ocorrências de moradores (dado sensível/LGPD: autor ou síndico do condomínio)
    if buscar_todos or prefixo == 'ocorrencias':
        ocorrencias = list(Ocorrencia.objects.select_related('autor').filter(foto=rel_path))
        if ocorrencias:
            encontrado = True
            for oc in ocorrencias:
                if oc.condominio_id in cond_ids and (eh_sindico or _eh_dono_morador(oc.autor)):
                    return True, True

    # 7. Feedbacks de moradores (autor ou síndico do condomínio)
    if buscar_todos or prefixo == 'feedbacks':
        feedbacks = list(FeedbackMorador.objects.select_related('morador').filter(foto=rel_path))
        if feedbacks:
            encontrado = True
            for fb in feedbacks:
                if fb.condominio_id in cond_ids and (eh_sindico or _eh_dono_morador(fb.morador)):
                    return True, True

    # 8. Solicitações e foto de conclusão de O.S. (compartilháveis entre OS concluída e Solicitação de origem)
    if buscar_todos or prefixo in ('solicitacoes', 'os_zelador_conclusao'):
        solicitacoes = list(Solicitacao.objects.select_related('morador').filter(arquivo=rel_path))
        if solicitacoes:
            encontrado = True
            for sol in solicitacoes:
                if sol.condominio_id in cond_ids and (
                    eh_sindico
                    or eh_porteiro
                    or eh_zelador
                    or _eh_dono_morador(sol.morador)
                    or sol.criado_por_id == user.id
                ):
                    return True, True

        ordens = list(
            OrdemServico.objects.select_related('solicitacao_origem__morador').filter(foto_conclusao=rel_path)
        )
        if ordens:
            encontrado = True
            for os_obj in ordens:
                sol_orig = os_obj.solicitacao_origem
                eh_solicitante = bool(
                    sol_orig and (_eh_dono_morador(sol_orig.morador) or sol_orig.criado_por_id == user.id)
                )
                if os_obj.condominio_id in cond_ids and (eh_sindico or eh_zelador or eh_solicitante):
                    return True, True

    # 9. Ordens de Serviço da Zeladoria
    if buscar_todos or prefixo == 'os_zelador':
        os_zel = list(OrdemServicoZelador.objects.filter(foto=rel_path))
        if os_zel:
            encontrado = True
            for obj in os_zel:
                if obj.condominio_id in cond_ids and (eh_sindico or eh_zelador):
                    return True, True

    # 10. Livro de Ocorrências da Zeladoria
    if buscar_todos or prefixo == 'ocorrencias_zelador':
        livro_zel = list(LivroOcorrenciaZelador.objects.filter(foto=rel_path))
        if livro_zel:
            encontrado = True
            for obj in livro_zel:
                if obj.condominio_id in cond_ids and (eh_sindico or eh_zelador):
                    return True, True

    return encontrado, False


def servir_midia_protegida(request, path):
    """
    Entrega arquivos de MEDIA_ROOT apenas para usuários autenticados e autorizados
    no condomínio dono do arquivo, com proteção contra path traversal e nosniff.
    """
    if not request.user.is_authenticated:
        return HttpResponseForbidden("Autenticação obrigatória para acessar arquivos de mídia.")

    media_root = os.path.abspath(str(settings.MEDIA_ROOT))
    try:
        full_path = safe_join(media_root, path)
    except (SuspiciousFileOperation, ValueError):
        raise Http404("Arquivo não encontrado.")

    if not os.path.isfile(full_path):
        raise Http404("Arquivo não encontrado.")

    rel_path = os.path.relpath(full_path, media_root).replace('\\', '/')
    if rel_path.startswith('..') or rel_path == '.':
        raise Http404("Arquivo não encontrado.")

    encontrado, autorizado = _usuario_autorizado_para_midia(request, rel_path)
    if not autorizado:
        if encontrado:
            return HttpResponseForbidden("Você não tem permissão para acessar este arquivo.")
        raise Http404("Arquivo não encontrado.")

    ext = os.path.splitext(full_path)[1].lower()
    mime_seguros = {
        '.jpg': 'image/jpeg',
        '.jpeg': 'image/jpeg',
        '.png': 'image/png',
        '.webp': 'image/webp',
        '.pdf': 'application/pdf',
    }
    if ext in mime_seguros:
        content_type = mime_seguros[ext]
        as_attachment = False
    else:
        content_type = 'application/octet-stream'
        as_attachment = True

    response = FileResponse(
        open(full_path, 'rb'),
        content_type=content_type,
        as_attachment=as_attachment,
        filename=os.path.basename(full_path),
    )
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'private, max-age=300'
    return response


@require_http_methods(["GET", "HEAD"])
def logo_publica_condominio(request, codigo_convite):
    """
    Rota institucional somente-leitura escopada por UUID (codigo_convite)
    exclusivamente para a logo do condomínio no manifest PWA dinâmico e og:image de convites.
    """
    condominio = get_object_or_404(Condominio, codigo_convite=codigo_convite)
    full_path, content_type = obter_caminho_logo_condominio(condominio)
    if not full_path or not content_type:
        raise Http404("Logo não encontrada.")

    with open(full_path, 'rb') as arquivo_logo:
        conteudo_logo = arquivo_logo.read()

    response = HttpResponse(conteudo_logo, content_type=content_type)
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'public, max-age=3600'
    return response


def _parse_datetime_local(raw_value):
    dt = parse_datetime((raw_value or '').strip())
    if not dt:
        return None
    if settings.USE_TZ and timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone.get_current_timezone())
    return dt


def _format_datetime_local(dt):
    if not dt:
        return ''
    if timezone.is_aware(dt):
        dt = timezone.localtime(dt)
    return dt.strftime('%Y-%m-%dT%H:%M')


def _validar_dados_pauta(request, cond):
    titulo = (request.POST.get('titulo') or '').strip()
    descricao = (request.POST.get('descricao') or '').strip()
    data_inicio_raw = (request.POST.get('data_inicio') or '').strip()
    data_fim_raw = (request.POST.get('data_fim') or '').strip()
    abrangencia = (
        (request.POST.get('abrangencia') or '').strip()
        if 'abrangencia' in request.POST
        else 'GERAL'
    )

    opcoes = [opt.strip() for opt in request.POST.getlist('opcoes[]') if opt.strip()]

    if not (titulo and descricao and data_inicio_raw and data_fim_raw and len(opcoes) >= 2):
        return None, "Preencha todos os campos e adicione pelo menos 2 opções."

    if abrangencia not in {'GERAL', 'BLOCO', 'MANUAL'}:
        return None, "Abrangência da votação inválida."

    dt_inicio = _parse_datetime_local(data_inicio_raw)
    dt_fim = _parse_datetime_local(data_fim_raw)
    if not dt_inicio or not dt_fim:
        return None, "Datas de início e fim inválidas."

    if dt_fim <= dt_inicio:
        return None, "A data/hora de fim deve ser posterior à data/hora de início."

    bloco_alvo = None
    moradores_autorizados = []

    if abrangencia == 'BLOCO':
        bloco_alvo = (request.POST.get('bloco_alvo') or '').strip()
        if not bloco_alvo:
            return None, "Selecione um bloco alvo para a votação por bloco."
        bloco_existe = Morador.objects.filter(
            condominio=cond, bloco=bloco_alvo
        ).exclude(bloco='').exists()
        if not bloco_existe:
            return None, "O bloco selecionado não pertence ao condomínio ativo."
    elif abrangencia == 'MANUAL':
        raw_ids = [item.strip() for item in request.POST.getlist('votos_autorizados') if item.strip()]
        if not raw_ids:
            return None, "Selecione pelo menos um morador autorizado para a votação manual."
        ids_unicos = set()
        for item in raw_ids:
            if not item.isdigit():
                return None, "Lista de moradores autorizados contém identificadores inválidos."
            ids_unicos.add(int(item))
        moradores_autorizados = list(
            Morador.objects.filter(
                id__in=ids_unicos,
                condominio=cond,
                status_aprovacao='APROVADO',
            )
        )
        if len(moradores_autorizados) != len(ids_unicos):
            return None, (
                "Um ou mais moradores selecionados não pertencem a este condomínio "
                "ou não estão com o cadastro aprovado."
            )

    return {
        'titulo': titulo,
        'descricao': descricao,
        'data_inicio': dt_inicio,
        'data_fim': dt_fim,
        'opcoes': opcoes,
        'voto_secreto': request.POST.get('voto_secreto') == 'on',
        'abrangencia': abrangencia,
        'bloco_alvo': bloco_alvo,
        'moradores_autorizados': moradores_autorizados,
    }, None


@login_required
def sindico_criar_pauta(request):
    if not (is_sindico(request.user) or request.user.is_superuser):
        messages.error(request, "Sem permissão.")
        return redirect('home')
        
    cond = get_condominio_ativo(request)
    if not cond:
        messages.error(request, "Condomínio não encontrado.")
        return redirect('sindico_home')

    if request.method == 'POST':
        dados, erro = _validar_dados_pauta(request, cond)
        if erro:
            messages.error(request, erro)
        else:
            try:
                with transaction.atomic():
                    pauta = Pauta.objects.create(
                        condominio=cond,
                        titulo=dados['titulo'],
                        descricao=dados['descricao'],
                        data_inicio=dados['data_inicio'],
                        data_fim=dados['data_fim'],
                        voto_secreto=dados['voto_secreto'],
                        abrangencia=dados['abrangencia'],
                        bloco_alvo=dados['bloco_alvo'],
                    )
                    for texto_opcao in dados['opcoes']:
                        Opcao.objects.create(pauta=pauta, texto=texto_opcao)
                    if dados['abrangencia'] == 'MANUAL':
                        pauta.votos_autorizados.set(dados['moradores_autorizados'])

                # Dispara notificações push apenas aos moradores elegíveis e aprovados do condomínio
                try:
                    url_pautas = reverse('morador_pautas_lista')
                    moradores_notificar = Morador.objects.select_related('usuario').filter(
                        condominio=cond,
                        status_aprovacao='APROVADO',
                        usuario__isnull=False,
                    )
                    if dados['abrangencia'] == 'BLOCO':
                        moradores_notificar = moradores_notificar.filter(bloco=dados['bloco_alvo'])
                    elif dados['abrangencia'] == 'MANUAL':
                        moradores_notificar = moradores_notificar.filter(
                            id__in=[m.id for m in dados['moradores_autorizados']]
                        )
                    disparar_push_em_lote(
                        usuarios=[m.usuario for m in moradores_notificar],
                        titulo="Nova Assembleia Digital",
                        mensagem=f"Votação aberta: {pauta.titulo}",
                        link=url_pautas,
                        condominio=cond,
                        tag=f"pauta-{pauta.id}",
                    )
                except Exception as ex:
                    print("Erro ao disparar push:", ex)

                messages.success(request, "Pauta criada com sucesso!")
                return redirect('sindico_criar_pauta')
            except Exception as e:
                messages.error(request, f"Erro ao criar pauta: {str(e)}")

    agora = timezone.now()
    pautas_todas = list(
        Pauta.objects.filter(condominio=cond)
        .prefetch_related('opcoes', 'votos_autorizados')
        .order_by('-data_inicio')
    )
    pautas_ativas = []
    pautas_agendadas = []
    pautas_encerradas = []
    pautas_edit_data = {}

    for pauta in pautas_todas:
        status_atual = obter_status_pauta(pauta, agora)
        quorum = calcular_quorum_pauta(pauta)
        pauta.status_atual = status_atual
        pauta.quorum = quorum
        pauta.total_votos = quorum['total_votantes']
        pauta.pode_editar_excluir = (pauta.total_votos == 0)
        pauta.data_inicio_local = _format_datetime_local(pauta.data_inicio)
        pauta.data_fim_local = _format_datetime_local(pauta.data_fim)

        if status_atual == 'ATIVA':
            pautas_ativas.append(pauta)
        elif status_atual == 'AGENDADA':
            pautas_agendadas.append(pauta)
        else:
            pautas_encerradas.append(pauta)

        if pauta.pode_editar_excluir:
            autorizados = [
                m for m in pauta.votos_autorizados.all()
                if m.condominio_id == cond.id
            ]
            autorizados_ids = [m.id for m in autorizados]
            autorizados_blocos = sorted({
                (m.bloco or '').strip()
                for m in autorizados
                if (m.bloco or '').strip()
            })
            autorizados_sem_bloco = [
                {'id': m.id, 'nome': m.nome, 'apartamento': m.apartamento}
                for m in autorizados
                if not (m.bloco or '').strip()
            ]
            pautas_edit_data[str(pauta.id)] = {
                'id': pauta.id,
                'edit_url': reverse('sindico_editar_pauta', kwargs={'pauta_id': pauta.id}),
                'titulo': pauta.titulo,
                'descricao': pauta.descricao,
                'data_inicio': pauta.data_inicio_local,
                'data_fim': pauta.data_fim_local,
                'voto_secreto': pauta.voto_secreto,
                'abrangencia': pauta.abrangencia,
                'bloco_alvo': pauta.bloco_alvo or '',
                'opcoes': [op.texto for op in pauta.opcoes.all()],
                'votos_autorizados_ids': autorizados_ids,
                'votos_autorizados_blocos': autorizados_blocos,
                'votos_autorizados_sem_bloco': autorizados_sem_bloco,
            }

    contadores_status = {
        'todas': len(pautas_todas),
        'ativas': len(pautas_ativas),
        'agendadas': len(pautas_agendadas),
        'encerradas': len(pautas_encerradas),
    }

    blocos_disponiveis = Morador.objects.filter(condominio=cond).values_list('bloco', flat=True).distinct().exclude(bloco__isnull=True).exclude(bloco__exact='').order_by('bloco')

    return render(request, 'sindico/criar_pauta.html', {
        'condominio_atual': cond,
        'condominio': cond,
        'pautas': pautas_todas,
        'pautas_ativas': pautas_ativas,
        'pautas_agendadas': pautas_agendadas,
        'pautas_encerradas': pautas_encerradas,
        'contadores_status': contadores_status,
        'pautas_edit_data': pautas_edit_data,
        'blocos_disponiveis': blocos_disponiveis,
    })


@login_required
def sindico_encerrar_pauta(request, pauta_id):
    if not (is_sindico(request.user) or request.user.is_superuser):
        messages.error(request, "Sem permissão.")
        return redirect('home')

    if request.method != 'POST':
        return redirect('sindico_criar_pauta')

    cond = get_condominio_ativo(request)
    if not cond:
        messages.error(request, "Condomínio não encontrado.")
        return redirect('sindico_home')

    with transaction.atomic():
        pauta = get_object_or_404(Pauta.objects.select_for_update(), id=pauta_id, condominio=cond)
        agora = timezone.now()
        if obter_status_pauta(pauta, agora) != 'ATIVA':
            messages.error(request, "Apenas pautas ativas podem ser encerradas antecipadamente.")
            return redirect('sindico_criar_pauta')

        pauta.data_fim = agora
        pauta.save(update_fields=['data_fim'])

    messages.success(request, f"Pauta '{pauta.titulo}' encerrada antecipadamente com sucesso!")
    return redirect('sindico_criar_pauta')


@login_required
def sindico_prorrogar_pauta(request, pauta_id):
    if not (is_sindico(request.user) or request.user.is_superuser):
        messages.error(request, "Sem permissão.")
        return redirect('home')

    if request.method != 'POST':
        return redirect('sindico_criar_pauta')

    cond = get_condominio_ativo(request)
    if not cond:
        messages.error(request, "Condomínio não encontrado.")
        return redirect('sindico_home')

    nova_dt_fim = _parse_datetime_local(request.POST.get('nova_data_fim'))
    if not nova_dt_fim:
        messages.error(request, "Informe uma nova data/hora de encerramento válida.")
        return redirect('sindico_criar_pauta')

    with transaction.atomic():
        pauta = get_object_or_404(Pauta.objects.select_for_update(), id=pauta_id, condominio=cond)
        agora = timezone.now()
        if obter_status_pauta(pauta, agora) not in ('ATIVA', 'AGENDADA'):
            messages.error(request, "Apenas pautas ativas ou agendadas podem ter o prazo prorrogado.")
            return redirect('sindico_criar_pauta')

        if nova_dt_fim <= agora or nova_dt_fim <= pauta.data_inicio:
            messages.error(
                request,
                "A nova data/hora de fim deve ser posterior ao horário atual e à data/hora de início da pauta.",
            )
            return redirect('sindico_criar_pauta')

        pauta.data_fim = nova_dt_fim
        pauta.save(update_fields=['data_fim'])

    messages.success(request, f"Prazo da pauta '{pauta.titulo}' prorrogado com sucesso!")
    return redirect('sindico_criar_pauta')


@login_required
def sindico_editar_pauta(request, pauta_id):
    if not (is_sindico(request.user) or request.user.is_superuser):
        messages.error(request, "Sem permissão.")
        return redirect('home')

    if request.method != 'POST':
        return redirect('sindico_criar_pauta')

    cond = get_condominio_ativo(request)
    if not cond:
        messages.error(request, "Condomínio não encontrado.")
        return redirect('sindico_home')

    dados, erro = _validar_dados_pauta(request, cond)
    if erro:
        messages.error(request, erro)
        return redirect('sindico_criar_pauta')

    with transaction.atomic():
        pauta = get_object_or_404(Pauta.objects.select_for_update(), id=pauta_id, condominio=cond)
        if pauta.votos.exists():
            messages.error(request, "Não é possível editar uma pauta que já possui votos registrados.")
            return redirect('sindico_criar_pauta')

        pauta.titulo = dados['titulo']
        pauta.descricao = dados['descricao']
        pauta.data_inicio = dados['data_inicio']
        pauta.data_fim = dados['data_fim']
        pauta.voto_secreto = dados['voto_secreto']
        pauta.abrangencia = dados['abrangencia']
        pauta.bloco_alvo = dados['bloco_alvo']
        pauta.save()

        pauta.opcoes.all().delete()
        for texto_opcao in dados['opcoes']:
            Opcao.objects.create(pauta=pauta, texto=texto_opcao)

        if dados['abrangencia'] == 'MANUAL':
            pauta.votos_autorizados.set(dados['moradores_autorizados'])
        else:
            pauta.votos_autorizados.clear()

    messages.success(request, f"Pauta '{pauta.titulo}' atualizada com sucesso!")
    return redirect('sindico_criar_pauta')


@login_required
def sindico_excluir_pauta(request, pauta_id):
    if not (is_sindico(request.user) or request.user.is_superuser):
        messages.error(request, "Sem permissão.")
        return redirect('home')

    if request.method != 'POST':
        return redirect('sindico_criar_pauta')

    cond = get_condominio_ativo(request)
    if not cond:
        messages.error(request, "Condomínio não encontrado.")
        return redirect('sindico_home')

    with transaction.atomic():
        pauta = get_object_or_404(Pauta.objects.select_for_update(), id=pauta_id, condominio=cond)
        if pauta.votos.exists():
            messages.error(request, "Não é possível excluir uma pauta que já possui votos registrados.")
            return redirect('sindico_criar_pauta')

        titulo_excluido = pauta.titulo
        pauta.delete()

    messages.success(request, f"Pauta '{titulo_excluido}' excluída com sucesso!")
    return redirect('sindico_criar_pauta')


@login_required
def sindico_ata_pauta(request, pauta_id):
    if not (is_sindico(request.user) or request.user.is_superuser):
        messages.error(request, "Sem permissão.")
        return redirect('home')

    cond = get_condominio_ativo(request)
    if not cond:
        messages.error(request, "Condomínio não encontrado.")
        return redirect('sindico_home')

    pauta = get_object_or_404(
        Pauta.objects.select_related('condominio'),
        id=pauta_id,
        condominio=cond,
    )

    agora = timezone.now()
    resumo = montar_resumo_apuracao_pauta(pauta, agora=agora)
    codigo_autenticidade = gerar_codigo_autenticidade_ata(
        pauta,
        resumo['quorum'],
        resumo['opcoes_apuradas'],
        status=resumo['status'],
    )

    def _formatar_unidade_label(bloco, apartamento):
        b = (bloco or '').strip()
        a = (apartamento or '').strip()
        return f"Bloco {b} - Apto {a}" if b else f"Apto {a}"

    votos_detalhados = None
    unidades_participantes = None

    if pauta.voto_secreto:
        # Sigilo absoluto no backend: consulta estrita somente a (bloco, apartamento),
        # sem carregar opção escolhida ou data/hora individual e ordenada por unidade.
        pares_unidades = list(pauta.votos.values_list('bloco', 'apartamento'))
        pares_unidades.sort(key=lambda par: chave_ordenacao_unidade(par[0], par[1]))
        unidades_participantes = [
            {
                'bloco': (b or '').strip(),
                'apartamento': (a or '').strip(),
                'unidade_label': _formatar_unidade_label(b, a),
            }
            for b, a in pares_unidades
        ]
    else:
        votos_qs = list(pauta.votos.select_related('opcao_escolhida').all())
        votos_qs.sort(key=lambda v: chave_ordenacao_unidade(v.bloco, v.apartamento))
        votos_detalhados = [
            {
                'bloco': (v.bloco or '').strip(),
                'apartamento': (v.apartamento or '').strip(),
                'unidade_label': _formatar_unidade_label(v.bloco, v.apartamento),
                'opcao_texto': v.opcao_escolhida.texto,
                'data_voto_local': timezone.localtime(v.data_voto) if timezone.is_aware(v.data_voto) else v.data_voto,
            }
            for v in votos_qs
        ]

    try:
        sindico_perfil = getattr(request.user, 'sindico', None)
    except (ObjectDoesNotExist, AttributeError):
        sindico_perfil = None

    emissor_nome = (
        (sindico_perfil.nome if sindico_perfil and sindico_perfil.nome else None)
        or request.user.get_full_name()
        or request.user.username
    )

    data_inicio_local = timezone.localtime(pauta.data_inicio) if timezone.is_aware(pauta.data_inicio) else pauta.data_inicio
    data_fim_local = timezone.localtime(pauta.data_fim) if timezone.is_aware(pauta.data_fim) else pauta.data_fim
    emitido_em_local = timezone.localtime(agora) if timezone.is_aware(agora) else agora

    if pauta.abrangencia == 'GERAL':
        abrangencia_descricao = "Geral (Todas as unidades aprovadas)"
    elif pauta.abrangencia == 'BLOCO':
        abrangencia_descricao = f"Por Bloco (Bloco {pauta.bloco_alvo})"
    else:
        abrangencia_descricao = "Lista Manual (Moradores autorizados)"

    return render(request, 'sindico/ata_pauta.html', {
        'condominio': pauta.condominio,
        'pauta': pauta,
        'status': resumo['status'],
        'status_label': resumo['status_label'],
        'quorum': resumo['quorum'],
        'abstencoes': resumo['abstencoes'],
        'opcoes_apuradas': resumo['opcoes_apuradas'],
        'resultado_tipo': resumo['resultado_tipo'],
        'opcoes_vencedoras': resumo['opcoes_vencedoras'],
        'votos_detalhados': votos_detalhados,
        'unidades_participantes': unidades_participantes,
        'abrangencia_descricao': abrangencia_descricao,
        'data_inicio_local': data_inicio_local,
        'data_fim_local': data_fim_local,
        'emitido_em_local': emitido_em_local,
        'emissor_nome': emissor_nome,
        'codigo_autenticidade': codigo_autenticidade,
    })

@login_required
def api_moradores_por_bloco(request):
    if not (is_sindico(request.user) or request.user.is_superuser):
        return JsonResponse({'error': 'Acesso negado'}, status=403)
    
    cond = get_condominio_ativo(request)
    if not cond:
        return JsonResponse({'error': 'Condomínio não encontrado'}, status=400)

    bloco = (request.GET.get('bloco') or '').strip()
    if not bloco:
        return JsonResponse({'moradores': []})
        
    moradores = Morador.objects.filter(condominio=cond, bloco=bloco, status_aprovacao='APROVADO').order_by('nome')
    data = [{'id': m.id, 'nome': m.nome, 'apartamento': m.apartamento} for m in moradores]
    return JsonResponse({'moradores': data})

@login_required
def sindico_resultados_pauta(request, pauta_id):
    if not (is_sindico(request.user) or request.user.is_superuser):
        return JsonResponse({'error': 'Sem permissão'}, status=403)

    cond = get_condominio_ativo(request)
    if not cond:
        return JsonResponse({'error': 'Condomínio não encontrado'}, status=400)
        
    pauta = get_object_or_404(Pauta, id=pauta_id, condominio=cond)
    
    resultados = []
    opcoes = pauta.opcoes.all()
    
    # Contagem de votos por opção
    for opcao in opcoes:
        resultados.append({
            'opcao_id': opcao.id,
            'texto': opcao.texto,
            'votos': opcao.votos.count()
        })
        
    votos_detalhados = []
    if not pauta.voto_secreto:
        for voto in pauta.votos.select_related('opcao_escolhida').all():
            votos_detalhados.append({
                'bloco': voto.bloco,
                'apartamento': voto.apartamento,
                'opcao_texto': voto.opcao_escolhida.texto
            })

    return JsonResponse({
        'pauta_titulo': pauta.titulo,
        'voto_secreto': pauta.voto_secreto,
        'status': obter_status_pauta(pauta),
        'quorum': calcular_quorum_pauta(pauta),
        'resultados': resultados,
        'votos_detalhados': votos_detalhados
    })

@login_required
def morador_pautas_lista(request):
    if getattr(request.user, 'tipo_usuario', '') == 'sindico':
        morador = obter_morador_aprovado(request.user)
        if not morador:
            messages.warning(
                request,
                "Para acessar as votações no Modo Morador, é necessário possuir um cadastro de morador aprovado vinculado à sua conta.",
            )
            return redirect('sindico_painel')
    else:
        try:
            morador = request.user.morador
        except (Morador.DoesNotExist, AttributeError):
            messages.error(request, "Acesso restrito a moradores.")
            return redirect('home')

    condominio = morador.condominio

    if not condominio or morador.status_aprovacao != 'APROVADO':
        if morador.status_aprovacao != 'APROVADO':
            messages.warning(request, "Seu cadastro está pendente de aprovação para participar das votações.")
        pautas_elegiveis = []
    else:
        pautas_elegiveis = obter_pautas_elegiveis_morador(morador, prefetch_opcoes=True)

    votos_por_pauta = obter_votos_unidade_morador(
        morador,
        pautas_elegiveis,
        incluir_opcao_abertas=True,
    )

    now = timezone.now()
    pautas_pendentes = []
    pautas_votadas = []
    pautas_agendadas = []
    pautas_encerradas = []
    comprovantes_data = {}
    resultados_data = {}
    aba_por_pauta = {}

    for pauta in pautas_elegiveis:
        status_atual = obter_status_pauta(pauta, agora=now)
        voto_unidade = votos_por_pauta.get(pauta.id)
        ja_votou = voto_unidade is not None

        pauta.status_atual = status_atual
        pauta.ja_votou = ja_votou
        pauta.resumo_apuracao = None
        pauta.comprovante_protocolo = None
        data_fim_local = timezone.localtime(pauta.data_fim) if timezone.is_aware(pauta.data_fim) else pauta.data_fim
        pauta.data_fim_iso = data_fim_local.isoformat()

        if voto_unidade is not None:
            protocolo = gerar_protocolo_voto(voto_unidade, pauta=pauta)
            pauta.comprovante_protocolo = protocolo
            bloco_voto = (voto_unidade.bloco or '').strip()
            apto_voto = (voto_unidade.apartamento or '').strip()
            unidade_label = f"Bloco {bloco_voto} · Apto {apto_voto}" if bloco_voto else f"Apto {apto_voto}"
            data_voto_local = (
                timezone.localtime(voto_unidade.data_voto)
                if timezone.is_aware(voto_unidade.data_voto)
                else voto_unidade.data_voto
            )
            comprovantes_data[str(pauta.id)] = {
                'pauta_id': pauta.id,
                'pauta_titulo': pauta.titulo,
                'condominio_nome': condominio.nome,
                'protocolo': protocolo,
                'bloco': bloco_voto,
                'apartamento': apto_voto,
                'unidade_label': unidade_label,
                'data_voto_formatada': data_voto_local.strftime('%d/%m/%Y às %H:%M:%S'),
                'voto_secreto': bool(pauta.voto_secreto),
                'modalidade_label': 'Secreta' if pauta.voto_secreto else 'Aberta',
                'opcao_texto': None if pauta.voto_secreto else voto_unidade.opcao_escolhida.texto,
            }

        if status_atual == 'AGENDADA':
            pautas_agendadas.append(pauta)
            aba_por_pauta[pauta.id] = 'agendadas'
        elif status_atual == 'ENCERRADA':
            resumo = montar_resumo_apuracao_pauta(pauta, agora=now)
            pauta.resumo_apuracao = resumo
            resultados_data[str(pauta.id)] = {
                'pauta_id': pauta.id,
                'pauta_titulo': pauta.titulo,
                'condominio_nome': condominio.nome,
                'voto_secreto': bool(pauta.voto_secreto),
                'modalidade_label': 'Secreta' if pauta.voto_secreto else 'Aberta',
                'data_fim_formatada': data_fim_local.strftime('%d/%m/%Y às %H:%M'),
                'quorum': resumo['quorum'],
                'abstencoes': resumo['abstencoes'],
                'resultado_tipo': resumo['resultado_tipo'],
                'opcoes_apuradas': resumo['opcoes_apuradas'],
                'opcoes_vencedoras': resumo['opcoes_vencedoras'],
            }
            pautas_encerradas.append(pauta)
            aba_por_pauta[pauta.id] = 'encerradas'
        else:
            if ja_votou:
                pautas_votadas.append(pauta)
                aba_por_pauta[pauta.id] = 'votadas'
            else:
                pautas_pendentes.append(pauta)
                aba_por_pauta[pauta.id] = 'pendentes'

    comprovante_abrir_id = None
    raw_comprovante = (request.GET.get('comprovante') or '').strip()
    if raw_comprovante.isdigit() and raw_comprovante in comprovantes_data:
        comprovante_abrir_id = int(raw_comprovante)

    if comprovante_abrir_id and comprovante_abrir_id in aba_por_pauta:
        aba_inicial = aba_por_pauta[comprovante_abrir_id]
    elif pautas_pendentes:
        aba_inicial = 'pendentes'
    elif pautas_votadas:
        aba_inicial = 'votadas'
    elif pautas_encerradas:
        aba_inicial = 'encerradas'
    elif pautas_agendadas:
        aba_inicial = 'agendadas'
    else:
        aba_inicial = 'pendentes'

    contadores_status = {
        'pendentes': len(pautas_pendentes),
        'votadas': len(pautas_votadas),
        'encerradas': len(pautas_encerradas),
        'agendadas': len(pautas_agendadas),
    }

    context = {
        'morador': morador,
        'pautas_pendentes': pautas_pendentes,
        'pautas_votadas': pautas_votadas,
        'pautas_ativas': pautas_pendentes + pautas_votadas,
        'pautas_encerradas': pautas_encerradas,
        'pautas_agendadas': pautas_agendadas,
        'contadores_status': contadores_status,
        'aba_inicial': aba_inicial,
        'comprovantes_data': comprovantes_data,
        'resultados_data': resultados_data,
        'comprovante_abrir_id': comprovante_abrir_id,
    }

    return render(request, 'morador/pautas_lista.html', context)

@login_required
def morador_votar_pauta(request, pauta_id):
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    prefere_html = (not is_ajax) and ('text/html' in request.headers.get('Accept', ''))

    def _erro_voto(mensagem, status_code):
        if prefere_html:
            messages.error(request, mensagem)
            return redirect('morador_pautas_lista')
        return JsonResponse({'error': mensagem}, status=status_code)

    if request.method != 'POST':
        return _erro_voto('Método não permitido', 405)

    if getattr(request.user, 'tipo_usuario', '') == 'sindico':
        morador = obter_morador_aprovado(request.user)
        if not morador:
            return _erro_voto(
                'Para votar no Modo Morador, é necessário possuir um cadastro de morador aprovado vinculado à sua conta.',
                403,
            )
    else:
        try:
            morador = request.user.morador
        except (Morador.DoesNotExist, AttributeError):
            return _erro_voto('Apenas moradores podem votar.', 403)

    if not morador.condominio_id or morador.status_aprovacao != 'APROVADO':
        return _erro_voto(
            'Seu cadastro precisa estar aprovado para participar desta votação.',
            403,
        )

    bloco_clean = (morador.bloco or '').strip()
    apto_clean = (morador.apartamento or '').strip()
    if not apto_clean:
        return _erro_voto('Seu cadastro precisa ter um apartamento informado para votar.', 400)

    pauta = get_object_or_404(Pauta, id=pauta_id, condominio=morador.condominio)

    if not morador_elegivel_pauta(morador, pauta):
        return _erro_voto('Você não está habilitado para votar nesta pauta.', 403)

    opcao_id = (request.POST.get('opcao_id') or '').strip()
    if not opcao_id:
        return _erro_voto('Nenhuma opção selecionada.', 400)

    opcao = get_object_or_404(Opcao, id=opcao_id, pauta=pauta)
    now = timezone.now()

    # Lazy Check: Validação do prazo da pauta
    if obter_status_pauta(pauta, now) != 'ATIVA':
        return _erro_voto('Votação fora do período permitido.', 400)

    try:
        with transaction.atomic():
            # Trava a linha da pauta para evitar condição de corrida na checagem da unidade
            pauta_locked = Pauta.objects.select_for_update().get(id=pauta.id, condominio=morador.condominio)
            now_locked = timezone.now()
            if obter_status_pauta(pauta_locked, now_locked) != 'ATIVA':
                return _erro_voto('Votação fora do período permitido.', 400)

            votos_unidade = obter_votos_unidade_morador(
                morador,
                [pauta_locked],
                incluir_opcao_abertas=False,
            )
            if pauta_locked.id in votos_unidade:
                return _erro_voto('A sua unidade já registrou um voto nesta pauta.', 403)

            voto = Voto.objects.create(
                pauta=pauta_locked,
                morador=morador,
                opcao_escolhida=opcao,
                bloco=bloco_clean,
                apartamento=apto_clean,
            )

        redirect_url = f"{reverse('morador_pautas_lista')}?comprovante={pauta_locked.id}"
        if is_ajax:
            return JsonResponse({
                'success': True,
                'message': 'Voto registrado com sucesso!',
                'redirect_url': redirect_url,
                'protocolo': gerar_protocolo_voto(voto, pauta=pauta_locked),
            })

        messages.success(request, 'Voto registrado com sucesso! Confira o comprovante da sua unidade.')
        return redirect(redirect_url)
    except IntegrityError:
        return _erro_voto('A sua unidade já registrou um voto nesta pauta.', 403)

# ----------------------------------------------------
# PÁGINA PÚBLICA DE CONVITE (ROTA WPP - TOKEN ASSINADO)
# ----------------------------------------------------
def convite_rota(request, token):
    try:
        reserva_id = validar_token_convite_reserva(token)
    except BadSignature:
        return HttpResponseForbidden("Link de convite inválido ou adulterado.")

    reserva = get_object_or_404(
        Reserva.objects.select_related('area__condominio', 'morador'),
        id=reserva_id,
        status='APROVADA',
    )
    logo_publica_url = None
    if reserva.area.condominio.logo:
        logo_publica_url = request.build_absolute_uri(
            reverse('logo_publica_condominio', kwargs={'codigo_convite': reserva.area.condominio.codigo_convite})
        )
    return render(request, 'convite_rota.html', {
        'reserva': reserva,
        'logo_publica_url': logo_publica_url,
    })

# ----------------------------------------------------
# MANIFEST.JSON DINÂMICO (PWA)
# ----------------------------------------------------
@require_http_methods(["GET", "HEAD"])
def manifest_dinamico(request, codigo_convite):
    condominio = get_object_or_404(Condominio, codigo_convite=codigo_convite)
    full_path, logo_mime = obter_caminho_logo_condominio(condominio)

    if full_path and logo_mime:
        icone_url = reverse(
            'logo_publica_condominio',
            kwargs={'codigo_convite': condominio.codigo_convite},
        )
        icons = [
            {"src": icone_url, "sizes": "192x192", "type": logo_mime, "purpose": "any"},
            {"src": icone_url, "sizes": "512x512", "type": logo_mime, "purpose": "any"},
            {"src": icone_url, "sizes": "192x192", "type": logo_mime, "purpose": "maskable"},
            {"src": icone_url, "sizes": "512x512", "type": logo_mime, "purpose": "maskable"},
        ]
    else:
        icons = [
            {"src": "/static/img/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "/static/img/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": "/static/img/icon-maskable-192.png", "sizes": "192x192", "type": "image/png", "purpose": "maskable"},
            {"src": "/static/img/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ]

    nome_condo = (condominio.nome or 'Condomínio').strip()
    short_name = nome_condo[:12].strip() or 'Condomínio'

    manifest_data = {
        "id": f"/?condominio={condominio.codigo_convite}",
        "name": nome_condo,
        "short_name": short_name,
        "description": "Sistema de Gestão Condominial",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": "#ffffff",
        "theme_color": "#3A89C9",
        "orientation": "portrait",
        "icons": icons,
    }

    response = JsonResponse(
        manifest_data,
        content_type="application/manifest+json; charset=utf-8",
    )
    response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response["X-Content-Type-Options"] = "nosniff"
    return response


# ----------------------------------------------------
# PWA DEDICADO DO SÍNDICO (MANIFEST + ÍCONES POR UUID)
# ----------------------------------------------------
def manifest_sindico(request, token):
    """
    Entrega o Web App Manifest exclusivo de um síndico via token UUID opaco,
    sem exigir autenticação (evita redirect 302 em checagens de fundo do PWA)
    e expondo apenas metadados públicos de aparência do aplicativo.
    """
    from django.contrib.auth import get_user_model
    from .pwa_sindico import usuario_eh_sindico_pwa

    UserModel = get_user_model()
    usuario = get_object_or_404(UserModel, pwa_token=token, is_active=True)
    if not usuario_eh_sindico_pwa(usuario):
        raise Http404("Manifest não encontrado.")

    branding = usuario.get_pwa_branding()
    manifest_data = {
        "id": "/sindico/",
        "name": branding["name"],
        "short_name": branding["short_name"],
        "start_url": "/sindico/",
        "scope": "/",
        "display": "standalone",
        "orientation": "portrait",
        "theme_color": branding["theme_color"],
        "background_color": branding["background_color"],
        "icons": [
            {
                "src": branding["icon_192_url"],
                "sizes": "192x192",
                "type": "image/png",
                "purpose": "any",
            },
            {
                "src": branding["icon_512_url"],
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "any",
            },
            {
                "src": branding["icon_512_url"],
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "maskable",
            },
        ],
    }

    response = JsonResponse(
        manifest_data,
        content_type="application/manifest+json; charset=utf-8",
    )
    response["Cache-Control"] = "no-cache"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def icone_pwa_sindico(request, token, tamanho):
    """
    Entrega o ícone PNG pré-gerado (180, 192 ou 512) do PWA do síndico via UUID opaco,
    com fallback automático para o ícone padrão estático caso o arquivo personalizado
    não exista em disco, lendo bytes dentro de context manager para evitar file-lock.
    """
    from django.contrib.auth import get_user_model
    from .pwa_sindico import (
        PWA_SINDICO_DEFAULT_STATIC_PATHS,
        PWA_SINDICO_SIZES,
        caminho_relativo_icone_pwa,
        usuario_eh_sindico_pwa,
    )

    if tamanho not in PWA_SINDICO_SIZES:
        raise Http404("Tamanho de ícone inválido.")

    UserModel = get_user_model()
    usuario = get_object_or_404(UserModel, pwa_token=token, is_active=True)
    if not usuario_eh_sindico_pwa(usuario):
        raise Http404("Ícone não encontrado.")

    full_path = None
    if usuario.pwa_logo and usuario.pwa_logo.name:
        media_root = os.path.abspath(str(settings.MEDIA_ROOT))
        rel_path = caminho_relativo_icone_pwa(usuario.pwa_token, tamanho)
        try:
            candidato = safe_join(media_root, rel_path)
        except (SuspiciousFileOperation, ValueError):
            candidato = None
        if candidato and os.path.isfile(candidato):
            full_path = candidato

    if not full_path:
        static_dir = os.path.abspath(os.path.join(str(settings.BASE_DIR), "static"))
        static_rel = PWA_SINDICO_DEFAULT_STATIC_PATHS[tamanho]
        try:
            candidato_static = safe_join(static_dir, static_rel)
        except (SuspiciousFileOperation, ValueError):
            raise Http404("Ícone não encontrado.")
        if not os.path.isfile(candidato_static):
            raise Http404("Ícone não encontrado.")
        full_path = candidato_static

    with open(full_path, "rb") as arquivo_png:
        conteudo_png = arquivo_png.read()

    response = HttpResponse(conteudo_png, content_type="image/png")
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "public, max-age=86400"
    return response


@require_http_methods(["GET", "HEAD"])
def service_worker(request):
    """
    Entrega o Service Worker na raiz do domínio (/sw.js) com escopo '/'
    e cabeçalhos anti-cache estritos para atualização imediata nos navegadores.
    """
    candidatos_dir = [
        os.path.abspath(os.path.join(str(settings.BASE_DIR), "static")),
    ]
    if getattr(settings, "STATIC_ROOT", None):
        candidatos_dir.append(os.path.abspath(str(settings.STATIC_ROOT)))

    full_path = None
    for base_dir in candidatos_dir:
        try:
            candidato = safe_join(base_dir, "sw.js")
        except (SuspiciousFileOperation, ValueError):
            continue
        if os.path.isfile(candidato):
            full_path = candidato
            break

    if not full_path:
        raise Http404("Service Worker não encontrado.")

    with open(full_path, "rb") as arquivo_sw:
        conteudo_sw = arquivo_sw.read()

    response = HttpResponse(
        conteudo_sw,
        content_type="application/javascript; charset=utf-8",
    )
    response["Service-Worker-Allowed"] = "/"
    response["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response["X-Content-Type-Options"] = "nosniff"
    return response
