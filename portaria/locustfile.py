"""
=============================================================================
 LOCUSTFILE — TESTE DE CARGA / BOMBARDEIO LOCAL
 Sistema de Gestão Condominial Antigravity
=============================================================================

 INSTALAÇÃO:
   pip install locust

 COMO EXECUTAR (LOCALHOST):
   1. Certifique-se de que o servidor Django está rodando:
      python manage.py runserver

   2. Em OUTRO terminal, na raiz do projeto, execute:
      locust -f portaria/locustfile.py --host=http://127.0.0.1:8000

   3. Abra o painel web do Locust no navegador:
      http://localhost:8089

   4. Configure no painel:
      - Number of users (pico de concorrência): 100
      - Spawn rate (users/second): 10
      - Host: http://127.0.0.1:8000

   5. Clique em "Start Swarming" e monitore os resultados em tempo real.

 PRÉ-REQUISITOS NO BANCO DE DADOS:
   Para que o bombardeio funcione, os seguintes usuários devem existir
   no banco de dados local. Crie-os via 'createsuperuser' ou pelo
   painel admin antes de rodar os testes:

   | Username     | Senha      | Tipo     |
   |-------------|------------|----------|
   | sindico_a   | mudar123   | sindico  |
   | morador_a   | mudar123   | morador  |
   | porteiro_a  | mudar123   | porteiro |
   | zelador_a   | mudar123   | zelador  |

   Ou ajuste as credenciais abaixo conforme seus usuários reais.

 MÉTRICAS OBSERVADAS:
   - Tempo de resposta médio (p50, p95, p99)
   - Taxa de erros (% de 4xx e 5xx)
   - Throughput (requests/segundo)
   - Detecção de timeouts e connection refused
=============================================================================
"""
import re
import random

from locust import HttpUser, task, between, tag, events


# ═══════════════════════════════════════════════════════════════════════
# CONFIGURAÇÃO DE CREDENCIAIS (ajuste conforme seu banco local)
# ═══════════════════════════════════════════════════════════════════════

USUARIOS_SINDICO = [
    {'username': 'sindico_a', 'password': 'mudar123'},
]

USUARIOS_MORADOR = [
    {'username': 'morador_a', 'password': 'mudar123'},
]

USUARIOS_PORTEIRO = [
    {'username': 'porteiro_a', 'password': 'mudar123'},
]

USUARIOS_ZELADOR = [
    {'username': 'zelador_a', 'password': 'mudar123'},
]


def extrair_csrf_token(response):
    """Extrai o csrfmiddlewaretoken de um formulário HTML."""
    match = re.search(
        r'name=["\']csrfmiddlewaretoken["\'] value=["\'](.*?)["\']',
        response.text
    )
    if match:
        return match.group(1)
    # Tenta extrair do cookie
    return response.cookies.get('csrftoken', '')


class BaseAntigravityUser(HttpUser):
    """Classe base com lógica de login reutilizável."""
    abstract = True
    wait_time = between(1, 5)

    def _do_login(self, username, password):
        """Faz login via POST com CSRF."""
        # GET na página de login para pegar o token CSRF
        login_page = self.client.get('/login/', name='[GET] Login Page')
        csrf_token = extrair_csrf_token(login_page)

        # POST de autenticação
        response = self.client.post('/login/', data={
            'username': username,
            'password': password,
            'csrfmiddlewaretoken': csrf_token,
        }, name='[POST] Login', headers={
            'Referer': f'{self.host}/login/'
        })
        return response


# ═══════════════════════════════════════════════════════════════════════
# SÍNDICO: Simula navegação pesada no painel administrativo
# ═══════════════════════════════════════════════════════════════════════

class SindicoLoadUser(BaseAntigravityUser):
    """Simula um síndico navegando por todas as seções do painel."""
    weight = 3  # Peso relativo (3x mais síndicos)

    def on_start(self):
        creds = random.choice(USUARIOS_SINDICO)
        self._do_login(creds['username'], creds['password'])

    @task(5)
    @tag('sindico', 'dashboard')
    def acessar_home_sindico(self):
        self.client.get('/sindico/', name='[Síndico] Home')

    @task(4)
    @tag('sindico', 'moradores')
    def listar_moradores(self):
        self.client.get('/sindico/moradores/', name='[Síndico] Moradores')

    @task(4)
    @tag('sindico', 'solicitacoes')
    def listar_solicitacoes(self):
        self.client.get('/sindico/solicitacoes/', name='[Síndico] Solicitações')

    @task(3)
    @tag('sindico', 'avisos')
    def listar_avisos(self):
        self.client.get('/sindico/avisos/', name='[Síndico] Avisos')

    @task(3)
    @tag('sindico', 'reservas')
    def listar_reservas(self):
        self.client.get('/sindico/reservas/', name='[Síndico] Reservas')

    @task(2)
    @tag('sindico', 'financeiro')
    def acessar_financeiro(self):
        self.client.get('/sindico/financeiro/', name='[Síndico] Financeiro')

    @task(2)
    @tag('sindico', 'mensagens')
    def acessar_mensagens(self):
        self.client.get('/sindico/mensagens/', name='[Síndico] Mensagens')

    @task(2)
    @tag('sindico', 'ocorrencias')
    def listar_ocorrencias(self):
        self.client.get('/sindico/ocorrencias/', name='[Síndico] Ocorrências')

    @task(1)
    @tag('sindico', 'areas')
    def listar_areas_comuns(self):
        self.client.get('/sindico/areas-comuns/', name='[Síndico] Áreas Comuns')

    @task(1)
    @tag('sindico', 'documentos')
    def listar_documentos(self):
        self.client.get('/sindico/documentos/', name='[Síndico] Documentos')

    @task(1)
    @tag('sindico', 'notificacoes')
    def acessar_notificacoes(self):
        self.client.get('/sindico/notificacoes/', name='[Síndico] Notificações')

    @task(1)
    @tag('sindico', 'portaria')
    def gerenciar_portaria(self):
        self.client.get('/sindico/portaria/', name='[Síndico] Portaria')

    @task(1)
    @tag('sindico', 'tarefas')
    def acessar_tarefas(self):
        self.client.get('/sindico/tarefas/', name='[Síndico] Tarefas')

    @task(1)
    @tag('sindico', 'feedbacks')
    def acessar_feedbacks(self):
        self.client.get('/sindico/feedbacks/', name='[Síndico] Feedbacks')

    @task(1)
    @tag('sindico', 'perfil')
    def editar_perfil(self):
        self.client.get('/sindico/perfil/editar/', name='[Síndico] Perfil')


# ═══════════════════════════════════════════════════════════════════════
# MORADOR: Simula uso cotidiano do portal do morador
# ═══════════════════════════════════════════════════════════════════════

class MoradorLoadUser(BaseAntigravityUser):
    """Simula um morador navegando pelo portal."""
    weight = 5  # Peso maior — há mais moradores que síndicos

    def on_start(self):
        creds = random.choice(USUARIOS_MORADOR)
        self._do_login(creds['username'], creds['password'])

    @task(5)
    @tag('morador', 'dashboard')
    def acessar_home(self):
        self.client.get('/morador/', name='[Morador] Home')

    @task(4)
    @tag('morador', 'encomendas')
    def minhas_encomendas(self):
        self.client.get('/morador/encomendas/', name='[Morador] Encomendas')

    @task(4)
    @tag('morador', 'solicitacoes')
    def minhas_solicitacoes(self):
        self.client.get('/morador/solicitacoes/', name='[Morador] Solicitações')

    @task(3)
    @tag('morador', 'avisos')
    def ver_avisos(self):
        self.client.get('/morador/avisos/', name='[Morador] Avisos')

    @task(3)
    @tag('morador', 'reservas')
    def minhas_reservas(self):
        self.client.get('/morador/reservas/', name='[Morador] Reservas')

    @task(2)
    @tag('morador', 'areas')
    def areas_disponiveis(self):
        self.client.get('/morador/reservas/areas/', name='[Morador] Áreas Disponíveis')

    @task(2)
    @tag('morador', 'mensagens')
    def mensagens(self):
        self.client.get('/morador/mensagens/', name='[Morador] Mensagens')

    @task(2)
    @tag('morador', 'ocorrencias')
    def ocorrencias(self):
        self.client.get('/morador/ocorrencias/', name='[Morador] Ocorrências')

    @task(2)
    @tag('morador', 'financeiro')
    def financeiro(self):
        self.client.get('/morador/financeiro/', name='[Morador] Financeiro')

    @task(1)
    @tag('morador', 'documentos')
    def documentos(self):
        self.client.get('/morador/documentos/', name='[Morador] Documentos')

    @task(1)
    @tag('morador', 'feedback')
    def feedback(self):
        self.client.get('/morador/feedback/', name='[Morador] Feedback')

    @task(1)
    @tag('morador', 'perfil')
    def editar_perfil(self):
        self.client.get('/morador/perfil/editar/', name='[Morador] Perfil')


# ═══════════════════════════════════════════════════════════════════════
# PORTEIRO: Simula operações de portaria
# ═══════════════════════════════════════════════════════════════════════

class PorteiroLoadUser(BaseAntigravityUser):
    """Simula um porteiro operando o painel de portaria."""
    weight = 2

    def on_start(self):
        creds = random.choice(USUARIOS_PORTEIRO)
        self._do_login(creds['username'], creds['password'])

    @task(5)
    @tag('porteiro', 'dashboard')
    def acessar_home(self):
        self.client.get('/', name='[Porteiro] Home')

    @task(3)
    @tag('porteiro', 'api')
    def api_stats(self):
        self.client.get('/api/stats/', name='[Porteiro] API Stats')

    @task(2)
    @tag('porteiro', 'mensagens')
    def mensagens(self):
        self.client.get('/mensagens/', name='[Porteiro] Mensagens')

    @task(2)
    @tag('porteiro', 'historico')
    def historico_encomendas(self):
        self.client.get('/historico_encomendas/', name='[Porteiro] Histórico Encomendas')

    @task(2)
    @tag('porteiro', 'historico')
    def historico_solicitacoes(self):
        self.client.get('/historico_solicitacoes/', name='[Porteiro] Histórico Solicitações')


# ═══════════════════════════════════════════════════════════════════════
# ZELADOR: Simula operações do zelador
# ═══════════════════════════════════════════════════════════════════════

class ZeladorLoadUser(BaseAntigravityUser):
    """Simula um zelador navegando pelo portal operacional."""
    weight = 2

    def on_start(self):
        creds = random.choice(USUARIOS_ZELADOR)
        self._do_login(creds['username'], creds['password'])

    @task(5)
    @tag('zelador', 'dashboard')
    def acessar_home(self):
        self.client.get('/zelador/', name='[Zelador] Home')

    @task(4)
    @tag('zelador', 'os')
    def ordens_servico(self):
        self.client.get('/zelador/os/', name='[Zelador] Ordens de Serviço')

    @task(3)
    @tag('zelador', 'checklists')
    def checklists(self):
        self.client.get('/zelador/checklists/', name='[Zelador] Checklists')

    @task(2)
    @tag('zelador', 'agenda')
    def agenda(self):
        self.client.get('/zelador/agenda/', name='[Zelador] Agenda')

    @task(2)
    @tag('zelador', 'ocorrencias')
    def livro_ocorrencias(self):
        self.client.get('/zelador/ocorrencias/', name='[Zelador] Ocorrências')

    @task(2)
    @tag('zelador', 'estoque')
    def estoque(self):
        self.client.get('/zelador/estoque/', name='[Zelador] Estoque')

    @task(1)
    @tag('zelador', 'prestadores')
    def prestadores(self):
        self.client.get('/zelador/prestadores/', name='[Zelador] Prestadores')

    @task(1)
    @tag('zelador', 'avisos')
    def avisos(self):
        self.client.get('/zelador/avisos/', name='[Zelador] Avisos')


# ═══════════════════════════════════════════════════════════════════════
# VISITANTE ANÔNIMO: Simula ataques e acessos sem autenticação
# ═══════════════════════════════════════════════════════════════════════

class VisitanteAnonimoUser(BaseAntigravityUser):
    """
    Simula um atacante/bot tentando acessar rotas protegidas
    sem autenticação para verificar se o rate-limiting e
    redirecionamentos funcionam sob carga.
    """
    weight = 1

    def on_start(self):
        pass  # Sem login

    @task(5)
    @tag('anonimo', 'login')
    def bombardear_login(self):
        """Tenta login com credenciais inválidas."""
        login_page = self.client.get('/login/', name='[Anon] GET Login')
        csrf = extrair_csrf_token(login_page)
        self.client.post('/login/', data={
            'username': f'hacker_{random.randint(1, 9999)}',
            'password': 'tentativa_invalida',
            'csrfmiddlewaretoken': csrf,
        }, name='[Anon] POST Login Inválido', headers={
            'Referer': f'{self.host}/login/'
        })

    @task(3)
    @tag('anonimo', 'acesso_negado')
    def tentar_rotas_protegidas(self):
        """Tenta acessar rotas que exigem login."""
        rotas = [
            '/sindico/',
            '/morador/',
            '/zelador/',
            '/sindico/moradores/',
            '/sindico/financeiro/',
            '/api/stats/',
        ]
        rota = random.choice(rotas)
        self.client.get(rota, name=f'[Anon] {rota}')

    @task(1)
    @tag('anonimo', 'recuperar_senha')
    def acessar_recuperacao_senha(self):
        """Simula acesso à tela de recuperação de senha."""
        self.client.get('/recuperar-senha/', name='[Anon] Recuperar Senha')
