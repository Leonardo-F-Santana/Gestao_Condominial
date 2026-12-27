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

from django_ratelimit.decorators import ratelimit

from .models import Visitante, Morador, Encomenda, Solicitacao, Notificacao, Sindico, Porteiro, Condominio, Mensagem, PushSubscription, Reserva

from .utils import enviar_push_notification, disparar_push_individual, resolver_condominio_ativo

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

def popup_close(request):

    pass

    return render(request, 'popup_close.html')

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

                f'/morador/?visitante_id={visitante.id}'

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

                    '/morador/encomendas/'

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

                '/morador/solicitacoes/'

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

@csrf_exempt

@login_required

def salvar_inscricao_push(request):

    if request.user.is_authenticated and request.method == 'POST':

        try:

            data = json.loads(request.body)

            endpoint = data.get('endpoint')

            keys = data.get('keys', {})

            p256dh = keys.get('p256dh')

            auth = keys.get('auth')

            if endpoint and p256dh and auth:

                PushSubscription.objects.update_or_create(

                    usuario=request.user,

                    endpoint=endpoint,

                    defaults={'p256dh': p256dh, 'auth': auth}

                )

                request.user.receber_push = True

                request.user.save(update_fields=['receber_push'])

                return JsonResponse({'status': 'ok'})

        except Exception as e:

            pass

    return JsonResponse({'status': 'error'}, status=400)

@csrf_exempt

@login_required

def remover_subscricao(request):

    pass

    if request.user.is_authenticated and request.method == 'POST':

        try:

            data = json.loads(request.body)

            endpoint = data.get('endpoint')

            request.user.receber_push = False

            request.user.save(update_fields=['receber_push'])

            print(f"[RADAR] Preferência de Push desativada para {request.user.username}")

            if endpoint:

                PushSubscription.objects.filter(usuario=request.user, endpoint=endpoint).delete()

                print(f"[RADAR] Subscrição endpoint removida para o logado {request.user.username}")

            return JsonResponse({'status': 'sucesso', 'mensagem': 'Subscrição e preferências removidas.'})

        except json.JSONDecodeError:

            print("[RADAR ERRO] Falha ao decodificar JSON na remoção de subscrição.")

            request.user.receber_push = False

            request.user.save(update_fields=['receber_push'])

            return JsonResponse({'status': 'sucesso', 'mensagem': 'Desativado.'})

    return JsonResponse({'status': 'erro', 'mensagem': 'Requisição inválida.'}, status=400)

# ----------------------------------------------------
# NOVO MÓDULO: VOTAÇÃO ONLINE / ASSEMBLEIA DIGITAL
# ----------------------------------------------------
from django.db import IntegrityError
from django.http import JsonResponse
from .models import Pauta, Opcao, Voto
from portaria.views_sindico import get_condominio_ativo

@login_required
def sindico_criar_pauta(request):
    if request.user.tipo_usuario != 'sindico':
        messages.error(request, "Sem permissão.")
        return redirect('home')
        
    cond = get_condominio_ativo(request)
    if not cond:
        messages.error(request, "Condomínio não encontrado.")
        return redirect('sindico_home')

    if request.method == 'POST':
        titulo = request.POST.get('titulo')
        descricao = request.POST.get('descricao')
        data_inicio = request.POST.get('data_inicio')
        data_fim = request.POST.get('data_fim')
        
        opcoes = request.POST.getlist('opcoes[]')
        opcoes = [opt.strip() for opt in opcoes if opt.strip()]

        if not (titulo and descricao and data_inicio and data_fim and len(opcoes) >= 2):
            messages.error(request, "Preencha todos os campos e adicione pelo menos 2 opções.")
        else:
            voto_secreto = request.POST.get('voto_secreto') == 'on'
            try:
                from django.db import transaction
                with transaction.atomic():
                    pauta = Pauta.objects.create(
                        condominio=cond,
                        titulo=titulo,
                        descricao=descricao,
                        data_inicio=data_inicio,
                        data_fim=data_fim,
                        voto_secreto=voto_secreto
                    )
                    for texto_opcao in opcoes:
                        Opcao.objects.create(pauta=pauta, texto=texto_opcao)

                # Dispara notificações push aos moradores do condomínio
                try:
                    from django.urls import reverse
                    url_pautas = reverse('morador_pautas_lista')
                    moradores_notificar = Morador.objects.filter(condominio=cond, usuario__isnull=False)
                    for m in moradores_notificar:
                        disparar_push_individual(
                            usuario=m.usuario,
                            titulo="Nova Assembleia Digital",
                            mensagem=f"Votação aberta: {pauta.titulo}",
                            link=url_pautas
                        )
                except Exception as ex:
                    print("Erro ao disparar push:", ex)

                messages.success(request, "Pauta criada com sucesso!")
                return redirect('sindico_criar_pauta')
            except Exception as e:
                messages.error(request, f"Erro ao criar pauta: {str(e)}")

    agora = timezone.now()
    pautas_todas = Pauta.objects.filter(condominio=cond).order_by('-data_inicio')
    pautas_encerradas = pautas_todas.filter(data_fim__lt=agora)
    
    blocos_disponiveis = Morador.objects.filter(condominio=cond).values_list('bloco', flat=True).distinct().exclude(bloco__isnull=True).exclude(bloco__exact='').order_by('bloco')

    return render(request, 'sindico/criar_pauta.html', {
        'condominio_atual': cond, 
        'condominio': cond,
        'pautas': pautas_todas,
        'pautas_encerradas': pautas_encerradas,
        'blocos_disponiveis': blocos_disponiveis
    })

@login_required
def api_moradores_por_bloco(request):
    if request.user.tipo_usuario != 'sindico':
        return JsonResponse({'error': 'Acesso negado'}, status=403)
    
    try:
        from .views_sindico import get_condominio_ativo
        cond = get_condominio_ativo(request)
    except ImportError:
        cond = request.user.sindico.condominio

    bloco = request.GET.get('bloco')
    if not bloco:
        return JsonResponse({'moradores': []})
        
    moradores = Morador.objects.filter(condominio=cond, bloco=bloco, status_aprovacao='APROVADO').order_by('nome')
    data = [{'id': m.id, 'nome': m.nome, 'apartamento': m.apartamento} for m in moradores]
    return JsonResponse({'moradores': data})

@login_required
def sindico_resultados_pauta(request, pauta_id):
    if request.user.tipo_usuario != 'sindico':
        return JsonResponse({'error': 'Sem permissão'}, status=403)
        
    pauta = get_object_or_404(Pauta, id=pauta_id, condominio=get_condominio_ativo(request))
    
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
        'resultados': resultados,
        'votos_detalhados': votos_detalhados
    })

@login_required
def morador_pautas_lista(request):
    try:
        morador = request.user.morador
    except AttributeError:
        messages.error(request, "Acesso restrito a moradores.")
        return redirect('home')
        
    condominio = morador.condominio
    
    from django.db.models import Q
    if morador.status_aprovacao != 'APROVADO':
        pautas = Pauta.objects.none()
    else:
        pautas = Pauta.objects.filter(
            Q(condominio=condominio) &
            (
                Q(abrangencia='GERAL') |
                Q(abrangencia='BLOCO', bloco_alvo=morador.bloco) |
                Q(abrangencia='MANUAL', votos_autorizados=morador)
            )
        ).distinct().order_by('-data_inicio')
    
    now = timezone.now()
    pautas_ativas = []
    pautas_encerradas = []
    pautas_agendadas = []
    
    for pauta in pautas:
        # Verifica se o apartamento do morador já votou nesta pauta
        ja_votou = Voto.objects.filter(
            pauta=pauta, 
            bloco=morador.bloco, 
            apartamento=morador.apartamento
        ).exists()
        
        pauta.ja_votou = ja_votou
        
        if now < pauta.data_inicio:
            pautas_agendadas.append(pauta)
        elif now > pauta.data_fim:
            # Pauta encerrada: morador pode ver os resultados
            pauta.resultados = []
            for opcao in pauta.opcoes.all():
                pauta.resultados.append({
                    'texto': opcao.texto,
                    'votos': opcao.votos.count()
                })
            pautas_encerradas.append(pauta)
        else:
            pautas_ativas.append(pauta)
            
    context = {
        'morador': morador,
        'pautas_ativas': pautas_ativas,
        'pautas_encerradas': pautas_encerradas,
        'pautas_agendadas': pautas_agendadas
    }
    
    return render(request, 'morador/pautas_lista.html', context)

@login_required
def morador_votar_pauta(request, pauta_id):
    if request.method != 'POST':
        return JsonResponse({'error': 'Método não permitido'}, status=405)
        
    try:
        morador = request.user.morador
    except AttributeError:
        return JsonResponse({'error': 'Apenas moradores podem votar.'}, status=403)
        
    pauta = get_object_or_404(Pauta, id=pauta_id, condominio=morador.condominio)
    opcao_id = request.POST.get('opcao_id')
    
    if not opcao_id:
        return JsonResponse({'error': 'Nenhuma opção selecionada.'}, status=400)
        
    opcao = get_object_or_404(Opcao, id=opcao_id, pauta=pauta)
    now = timezone.now()
    
    # Lazy Check: Validação do prazo da pauta
    if now < pauta.data_inicio or now > pauta.data_fim:
        return JsonResponse({'error': 'Votação fora do período permitido.'}, status=400)
        
    # Voto Único e Isolamento da Unidade Física
    ja_votou = Voto.objects.filter(pauta=pauta, bloco=morador.bloco, apartamento=morador.apartamento).exists()
    if ja_votou:
        return JsonResponse({'error': 'A sua unidade já registrou um voto nesta pauta.'}, status=403)
        
    try:
        Voto.objects.create(
            pauta=pauta,
            morador=morador,
            opcao_escolhida=opcao,
            bloco=morador.bloco,
            apartamento=morador.apartamento
        )
        return JsonResponse({'success': True, 'message': 'Voto registrado com sucesso!'})
    except IntegrityError:
        return JsonResponse({'error': 'Ocorreu um erro ao processar o seu voto. (Restrição de unidade)'}, status=403)

# ----------------------------------------------------
# PÁGINA PÚBLICA DE CONVITE (ROTA WPP)
# ----------------------------------------------------
def convite_rota(request, reserva_id):
    reserva = get_object_or_404(Reserva, id=reserva_id)
    return render(request, 'convite_rota.html', {'reserva': reserva})

# ----------------------------------------------------
# MANIFEST.JSON DINÂMICO (PWA)
# ----------------------------------------------------
from django.http import JsonResponse

def manifest_dinamico(request, codigo_convite):
    condominio = get_object_or_404(Condominio, codigo_convite=codigo_convite)
    icone_url = condominio.logo.url if condominio.logo else "/static/img/icon-512.png"
    
    manifest_data = {
        "name": condominio.nome,
        "short_name": condominio.nome[:12],
        "description": "Sistema de Gestão Condominial",
        "gcm_sender_id": "103953800507",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": "#ffffff",
        "theme_color": "#3A89C9",
        "orientation": "portrait",
        "icons": [
            {"src": icone_url, "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": icone_url, "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": icone_url, "sizes": "192x192", "type": "image/png", "purpose": "maskable"},
            {"src": icone_url, "sizes": "512x512", "type": "image/png", "purpose": "maskable"}
        ]
    }
    
    response = JsonResponse(manifest_data)
    response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response
