"""
=============================================================================
 SUÍTE DE TESTES DE SEGURANÇA E AUTENTICAÇÃO
 Sistema de Gestão Condominial Antigravity
=============================================================================

 COMO EXECUTAR (localhost):
   cd "c:\\Users\\disci\\Desktop\\gestao_condominio - PostgreSQL"
   venv\\Scripts\\python manage.py test portaria.tests_security -v2

 OBJETIVO:
   - Simular ataques de força bruta no endpoint de login
   - Validar isolamento multi-tenant (IDOR)
   - Garantir que Síndico A NÃO acesse dados do Condomínio B
   - Verificar barreiras de permissão por tipo de usuário
=============================================================================
"""
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from django.contrib.auth import get_user_model

from portaria.models import (
    Condominio, Sindico, Morador, Porteiro, Zelador,
    Solicitacao, Aviso, Encomenda, OrdemServico, Notificacao,
    AreaComum, Reserva, Cobranca
)

User = get_user_model()


class BaseSecurityTestCase(TestCase):
    """Setup base com dois condomínios completamente isolados."""

    @classmethod
    def setUpTestData(cls):
        # ── Condomínio A ──
        cls.cond_a = Condominio.objects.create(
            nome='Condomínio Alfa',
            endereco='Rua A, 100',
            ativo=True
        )
        # ── Condomínio B ──
        cls.cond_b = Condominio.objects.create(
            nome='Condomínio Beta',
            endereco='Rua B, 200',
            ativo=True
        )

        # ── Síndico A ──
        cls.user_sindico_a = User.objects.create_user(
            username='sindico_a', password='Senha@Forte1',
            first_name='Carlos', tipo_usuario='sindico'
        )
        cls.user_sindico_a.condominios.add(cls.cond_a)
        cls.sindico_a = Sindico.objects.create(
            usuario=cls.user_sindico_a,
            nome='Carlos Síndico A',
            condominio=cls.cond_a
        )

        # ── Síndico B ──
        cls.user_sindico_b = User.objects.create_user(
            username='sindico_b', password='Senha@Forte2',
            first_name='Roberto', tipo_usuario='sindico'
        )
        cls.user_sindico_b.condominios.add(cls.cond_b)
        cls.sindico_b = Sindico.objects.create(
            usuario=cls.user_sindico_b,
            nome='Roberto Síndico B',
            condominio=cls.cond_b
        )

        # ── Morador A ──
        cls.user_morador_a = User.objects.create_user(
            username='morador_a', password='Senha@Morador1',
            first_name='João', tipo_usuario='morador'
        )
        cls.user_morador_a.condominios.add(cls.cond_a)
        cls.morador_a = Morador.objects.create(
            usuario=cls.user_morador_a,
            condominio=cls.cond_a,
            nome='João Morador A',
            apartamento='101',
            bloco='A'
        )

        # ── Morador B ──
        cls.user_morador_b = User.objects.create_user(
            username='morador_b', password='Senha@Morador2',
            first_name='Maria', tipo_usuario='morador'
        )
        cls.user_morador_b.condominios.add(cls.cond_b)
        cls.morador_b = Morador.objects.create(
            usuario=cls.user_morador_b,
            condominio=cls.cond_b,
            nome='Maria Morador B',
            apartamento='201',
            bloco='B'
        )

        # ── Zelador A ──
        cls.user_zelador_a = User.objects.create_user(
            username='zelador_a', password='Senha@Zelador1',
            first_name='Pedro', tipo_usuario='zelador'
        )
        cls.user_zelador_a.condominios.add(cls.cond_a)
        cls.zelador_obj_a = Zelador.objects.create(
            usuario=cls.user_zelador_a,
            nome='Pedro Zelador A',
            condominio=cls.cond_a
        )

        # ── Porteiro A ──
        cls.user_porteiro_a = User.objects.create_user(
            username='porteiro_a', password='Senha@Port1',
            first_name='Lucas', tipo_usuario='porteiro'
        )
        cls.user_porteiro_a.condominios.add(cls.cond_a)
        cls.porteiro_a = Porteiro.objects.create(
            usuario=cls.user_porteiro_a,
            nome='Lucas Porteiro A',
            condominio=cls.cond_a
        )

        # ── Solicitação do Cond A ──
        cls.solicitacao_a = Solicitacao.objects.create(
            tipo='MANUTENCAO',
            descricao='Torneira vazando no bloco A',
            condominio=cls.cond_a,
            morador=cls.morador_a,
            status='PENDENTE',
            criado_por=cls.user_morador_a
        )

        # ── Solicitação do Cond B ──
        cls.solicitacao_b = Solicitacao.objects.create(
            tipo='RECLAMACAO',
            descricao='Barulho excessivo no bloco B',
            condominio=cls.cond_b,
            morador=cls.morador_b,
            status='PENDENTE',
            criado_por=cls.user_morador_b
        )

        # ── Aviso do Cond A ──
        cls.aviso_a = Aviso.objects.create(
            condominio=cls.cond_a,
            titulo='Manutenção Elevador A',
            conteudo='Elevador será desligado amanhã.',
            criado_por=cls.user_sindico_a
        )

        # ── Aviso do Cond B ──
        cls.aviso_b = Aviso.objects.create(
            condominio=cls.cond_b,
            titulo='Festa Junina Cond B',
            conteudo='Festa dia 20.',
            criado_por=cls.user_sindico_b
        )

        # ── Área Comum Cond A ──
        cls.area_a = AreaComum.objects.create(
            condominio=cls.cond_a,
            nome='Salão de Festas A',
            capacidade=50,
            horario_abertura='08:00',
            horario_fechamento='22:00'
        )

        # ── Área Comum Cond B ──
        cls.area_b = AreaComum.objects.create(
            condominio=cls.cond_b,
            nome='Churrasqueira B',
            capacidade=20,
            horario_abertura='09:00',
            horario_fechamento='21:00'
        )

    def setUp(self):
        self.client = Client()


# ═══════════════════════════════════════════════════════════════════════
# 1. TESTES DE FORÇA BRUTA NO LOGIN
# ═══════════════════════════════════════════════════════════════════════

@override_settings(RATELIMIT_ENABLE=False)
class BruteForceLoginTest(BaseSecurityTestCase):
    """Simula tentativas massivas de login com credenciais erradas."""

    def test_multiplas_tentativas_senha_incorreta(self):
        """Garante que o sistema rejeita 50 tentativas de login inválidas sem conceder acesso."""
        login_url = reverse('login')
        for i in range(50):
            response = self.client.post(login_url, {
                'username': 'sindico_a',
                'password': f'senha_errada_{i}'
            })
            # Não deve redirecionar (302 = login válido)
            self.assertNotEqual(response.status_code, 302,
                                msg=f'Login aceito com senha errada na tentativa {i+1}!')

    def test_login_username_inexistente(self):
        """Garante que usernames inexistentes recebem erro genérico (sem vazar informação)."""
        login_url = reverse('login')
        for i in range(20):
            response = self.client.post(login_url, {
                'username': f'usuario_fantasma_{i}',
                'password': 'qualquersenha123'
            })
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, 'usuario_fantasma')

    def test_login_valido_apos_tentativas_falhas(self):
        """Verifica que após várias tentativas erradas, credencial correta funciona."""
        login_url = reverse('login')
        for i in range(10):
            self.client.post(login_url, {
                'username': 'sindico_a',
                'password': f'senha_errada_{i}'
            })
        # Login válido
        response = self.client.post(login_url, {
            'username': 'sindico_a',
            'password': 'Senha@Forte1'
        })
        self.assertEqual(response.status_code, 302,
                         msg='Login válido deveria retornar redirect 302')

    def test_login_sql_injection_username(self):
        """Testa payloads de SQL injection no campo de username."""
        login_url = reverse('login')
        payloads = [
            "' OR '1'='1",
            "admin'--",
            "'; DROP TABLE portaria_customuser; --",
            "1' UNION SELECT * FROM portaria_customuser --",
            "admin' OR 1=1 #",
        ]
        for payload in payloads:
            response = self.client.post(login_url, {
                'username': payload,
                'password': 'qualquer'
            })
            self.assertNotEqual(response.status_code, 302,
                                msg=f'SQL injection "{payload}" concedeu acesso!')

    def test_login_xss_no_campo_username(self):
        """Testa que payloads XSS no username não são refletidos na resposta."""
        login_url = reverse('login')
        xss_payloads = [
            '<script>alert("XSS")</script>',
            '"><img src=x onerror=alert(1)>',
            "';alert('XSS');//",
        ]
        for payload in xss_payloads:
            response = self.client.post(login_url, {
                'username': payload,
                'password': 'qualquer'
            })
            content = response.content.decode('utf-8', errors='ignore')
            self.assertNotIn('<script>alert', content,
                             msg=f'XSS refletido na resposta com payload: {payload}')
            self.assertNotIn('onerror=alert', content)


# ═══════════════════════════════════════════════════════════════════════
# 2. TESTES DE ISOLAMENTO MULTI-TENANT (IDOR)
# ═══════════════════════════════════════════════════════════════════════

class MultiTenantIsolationTest(BaseSecurityTestCase):
    """
    Verifica que o Síndico A NÃO pode:
    - Visualizar moradores do Condomínio B
    - Acessar/editar solicitações do Condomínio B
    - Editar/excluir avisos do Condomínio B
    - Acessar áreas comuns do Condomínio B
    """

    def _login_as(self, username, password):
        self.client.login(username=username, password=password)
        # Setar condomínio ativo na sessão
        user = User.objects.get(username=username)
        cond = user.condominios.first()
        if cond:
            session = self.client.session
            session['condominio_ativo_id'] = cond.id
            session.save()

    # ─── Moradores ────────────────────────────────────────────────────

    def test_sindico_a_nao_ve_moradores_cond_b(self):
        """Síndico A acessa lista de moradores; morador B NÃO deve aparecer."""
        self._login_as('sindico_a', 'Senha@Forte1')
        response = self.client.get(reverse('sindico_moradores'))
        content = response.content.decode('utf-8', errors='ignore')
        self.assertNotIn('Maria Morador B', content,
                         msg='FALHA CRÍTICA: Síndico A vê morador do Cond B!')
        self.assertIn('João Morador A', content,
                      msg='Síndico A deveria ver seu próprio morador.')

    def test_sindico_b_nao_ve_moradores_cond_a(self):
        """Síndico B acessa lista de moradores; morador A NÃO deve aparecer."""
        self._login_as('sindico_b', 'Senha@Forte2')
        response = self.client.get(reverse('sindico_moradores'))
        content = response.content.decode('utf-8', errors='ignore')
        self.assertNotIn('João Morador A', content,
                         msg='FALHA CRÍTICA: Síndico B vê morador do Cond A!')

    def test_sindico_a_nao_edita_morador_cond_b_via_idor(self):
        """
        IDOR: Síndico A tenta acessar diretamente URL de edição do morador B.
        Deve retornar 404 ou redirect (nunca 200 com dados).
        """
        self._login_as('sindico_a', 'Senha@Forte1')
        url = reverse('sindico_morador_editar', args=[self.morador_b.id])
        response = self.client.get(url)
        self.assertIn(response.status_code, [302, 403, 404],
                      msg=f'IDOR: Síndico A acessou edição de morador B! Status: {response.status_code}')

    def test_sindico_a_nao_exclui_morador_cond_b_via_idor(self):
        """
        IDOR: Síndico A tenta excluir morador B.
        Morador B deve continuar existindo.
        """
        self._login_as('sindico_a', 'Senha@Forte1')
        url = reverse('sindico_morador_excluir', args=[self.morador_b.id])
        response = self.client.post(url)
        self.assertIn(response.status_code, [302, 403, 404])
        self.assertTrue(
            Morador.objects.filter(id=self.morador_b.id).exists(),
            msg='FALHA GRAVE: Síndico A conseguiu excluir morador do Cond B!'
        )

    # ─── Solicitações ─────────────────────────────────────────────────

    def test_sindico_a_nao_ve_solicitacoes_cond_b(self):
        """Síndico A NÃO deve ver solicitações do Condomínio B."""
        self._login_as('sindico_a', 'Senha@Forte1')
        response = self.client.get(reverse('sindico_solicitacoes'))
        content = response.content.decode('utf-8', errors='ignore')
        self.assertNotIn('Barulho excessivo no bloco B', content,
                         msg='VAZAMENTO: Síndico A vê solicitação do Cond B!')

    def test_sindico_a_nao_responde_solicitacao_cond_b_via_idor(self):
        """
        IDOR: Síndico A tenta responder solicitação do Cond B diretamente.
        """
        self._login_as('sindico_a', 'Senha@Forte1')
        url = reverse('sindico_responder_solicitacao', args=[self.solicitacao_b.id])
        response = self.client.post(url, {
            'resposta': 'Intruso tentando responder',
            'status': 'CONCLUIDO'
        })
        self.assertIn(response.status_code, [302, 403, 404])
        self.solicitacao_b.refresh_from_db()
        self.assertEqual(self.solicitacao_b.status, 'PENDENTE',
                         msg='FALHA: Síndico A alterou status de solicitação do Cond B!')
        self.assertNotIn('Intruso', self.solicitacao_b.resposta_admin or '',
                         msg='FALHA: Síndico A injetou resposta em solicitação do Cond B!')

    # ─── Avisos ───────────────────────────────────────────────────────

    def test_sindico_a_nao_edita_aviso_cond_b_via_idor(self):
        """IDOR: Síndico A tenta editar aviso do Cond B."""
        self._login_as('sindico_a', 'Senha@Forte1')
        url = reverse('sindico_editar_aviso', args=[self.aviso_b.id])
        response = self.client.post(url, {
            'titulo': 'Aviso Hackeado',
            'conteudo': 'Conteúdo malicioso'
        })
        self.assertIn(response.status_code, [302, 403, 404])
        self.aviso_b.refresh_from_db()
        self.assertNotEqual(self.aviso_b.titulo, 'Aviso Hackeado',
                            msg='FALHA: Síndico A editou aviso do Cond B!')

    def test_sindico_a_nao_exclui_aviso_cond_b_via_idor(self):
        """IDOR: Síndico A tenta excluir aviso do Cond B."""
        self._login_as('sindico_a', 'Senha@Forte1')
        url = reverse('sindico_excluir_aviso', args=[self.aviso_b.id])
        response = self.client.post(url)
        self.assertIn(response.status_code, [302, 403, 404])
        self.assertTrue(
            Aviso.objects.filter(id=self.aviso_b.id).exists(),
            msg='FALHA: Síndico A excluiu aviso do Cond B!'
        )

    # ─── Áreas Comuns ─────────────────────────────────────────────────

    def test_sindico_a_nao_exclui_area_cond_b_via_idor(self):
        """IDOR: Síndico A tenta excluir área comum do Cond B."""
        self._login_as('sindico_a', 'Senha@Forte1')
        url = reverse('sindico_excluir_area', args=[self.area_b.id])
        response = self.client.post(url)
        self.assertIn(response.status_code, [302, 403, 404])
        self.assertTrue(
            AreaComum.objects.filter(id=self.area_b.id).exists(),
            msg='FALHA: Síndico A excluiu área comum do Cond B!'
        )


# ═══════════════════════════════════════════════════════════════════════
# 3. TESTES DE PERMISSÃO POR TIPO DE USUÁRIO
# ═══════════════════════════════════════════════════════════════════════

class PermissionEnforcementTest(BaseSecurityTestCase):
    """
    Verifica que cada tipo de usuário NÃO pode acessar
    painéis que não pertencem ao seu perfil.
    """

    def _login_as(self, username, password):
        self.client.login(username=username, password=password)
        user = User.objects.get(username=username)
        cond = user.condominios.first()
        if cond:
            session = self.client.session
            session['condominio_ativo_id'] = cond.id
            session.save()

    def test_morador_nao_acessa_painel_sindico(self):
        """Morador NÃO deve acessar nenhuma página do Síndico."""
        self._login_as('morador_a', 'Senha@Morador1')
        urls_sindico = [
            reverse('sindico_home'),
            reverse('sindico_moradores'),
            reverse('sindico_solicitacoes'),
            reverse('sindico_avisos'),
            reverse('sindico_financeiro'),
            reverse('sindico_reservas'),
        ]
        for url in urls_sindico:
            response = self.client.get(url)
            self.assertIn(response.status_code, [302, 403],
                          msg=f'Morador acessou página do Síndico: {url} (status {response.status_code})')

    def test_morador_nao_acessa_painel_zelador(self):
        """Morador NÃO deve acessar nenhuma página do Zelador."""
        self._login_as('morador_a', 'Senha@Morador1')
        urls_zelador = [
            reverse('zelador_home'),
            reverse('zelador_checklists'),
            reverse('zelador_os'),
            reverse('zelador_estoque'),
        ]
        for url in urls_zelador:
            response = self.client.get(url)
            self.assertIn(response.status_code, [302, 403],
                          msg=f'Morador acessou página do Zelador: {url} (status {response.status_code})')

    def test_porteiro_nao_acessa_painel_sindico(self):
        """Porteiro NÃO deve acessar nenhuma página do Síndico."""
        self._login_as('porteiro_a', 'Senha@Port1')
        urls_sindico = [
            reverse('sindico_moradores'),
            reverse('sindico_solicitacoes'),
            reverse('sindico_financeiro'),
        ]
        for url in urls_sindico:
            response = self.client.get(url)
            self.assertIn(response.status_code, [302, 403],
                          msg=f'Porteiro acessou página do Síndico: {url} (status {response.status_code})')

    def test_zelador_nao_acessa_painel_sindico(self):
        """Zelador NÃO deve acessar nenhuma página do Síndico."""
        self._login_as('zelador_a', 'Senha@Zelador1')
        urls_sindico = [
            reverse('sindico_moradores'),
            reverse('sindico_solicitacoes'),
            reverse('sindico_financeiro'),
            reverse('sindico_avisos'),
        ]
        for url in urls_sindico:
            response = self.client.get(url)
            self.assertIn(response.status_code, [302, 403],
                          msg=f'Zelador acessou página do Síndico: {url} (status {response.status_code})')

    def test_usuario_anonimo_nao_acessa_nada(self):
        """Usuário não autenticado é redirecionado para login em todas as rotas protegidas."""
        self.client.logout()
        urls_protegidas = [
            reverse('home'),
            reverse('sindico_home'),
            reverse('morador_home'),
            reverse('zelador_home'),
            reverse('sindico_moradores'),
            reverse('sindico_financeiro'),
        ]
        for url in urls_protegidas:
            response = self.client.get(url)
            self.assertIn(response.status_code, [302, 403],
                          msg=f'Usuário anônimo acessou rota protegida: {url}')

    def test_morador_nao_reseta_senha_de_outro_morador(self):
        """Morador A NÃO deve conseguir resetar senha do Morador B via IDOR."""
        self._login_as('morador_a', 'Senha@Morador1')
        url = reverse('sindico_resetar_senha', args=[self.morador_b.id])
        response = self.client.post(url)
        self.assertIn(response.status_code, [302, 403, 404],
                      msg='Morador acessou endpoint de resetar senha do Síndico!')


# ═══════════════════════════════════════════════════════════════════════
# 4. TESTES DE ENUMERAÇÃO E VAZAMENTO DE DADOS
# ═══════════════════════════════════════════════════════════════════════

class DataLeakageTest(BaseSecurityTestCase):
    """Verifica vazamento de dados sensíveis via respostas HTTP."""

    def _login_as(self, username, password):
        self.client.login(username=username, password=password)
        user = User.objects.get(username=username)
        cond = user.condominios.first()
        if cond:
            session = self.client.session
            session['condominio_ativo_id'] = cond.id
            session.save()

    def test_api_stats_nao_expoe_dados_sem_auth(self):
        """API de estatísticas NÃO deve retornar dados sem autenticação."""
        self.client.logout()
        response = self.client.get(reverse('api_stats'))
        self.assertIn(response.status_code, [302, 403],
                      msg='API stats acessível sem login!')

    def test_sindico_a_nao_acessa_dashboard_cond_b(self):
        """IDOR: Síndico A tenta acessar o dashboard do Condomínio B."""
        self._login_as('sindico_a', 'Senha@Forte1')
        url = reverse('sindico_dashboard', args=[self.cond_b.id])
        response = self.client.get(url)
        if response.status_code == 200:
            content = response.content.decode('utf-8', errors='ignore')
            self.assertNotIn('Condomínio Beta', content,
                             msg='VAZAMENTO: Síndico A viu dashboard do Cond B!')

    def test_morador_a_nao_ve_solicitacao_morador_b(self):
        """IDOR: Morador A tenta acessar solicitação específica do Morador B."""
        self._login_as('morador_a', 'Senha@Morador1')
        url = reverse('morador_ver_solicitacao', args=[self.solicitacao_b.id])
        response = self.client.get(url)
        self.assertIn(response.status_code, [302, 403, 404],
                      msg=f'VAZAMENTO: Morador A viu solicitação do Morador B! '
                          f'Status: {response.status_code}')
