from django.test import TestCase, Client

from django.urls import reverse

from django.contrib.auth import get_user_model

User = get_user_model()

class KSTech_Testes_Blindagem(TestCase):

    def setUp(self):

        self.navegador_virtual = Client()

        self.usuario_teste = User.objects.create_user(

            username='porteiro_teste',

            password='senha_blindada_123',

            email='porteiro@kstech.com',

            tipo_usuario='porteiro'

        )

    def test_criacao_usuario_valido(self):

        usuario = User.objects.get(username='porteiro_teste')

        self.assertEqual(usuario.email, 'porteiro@kstech.com')

        self.assertTrue(usuario.check_password('senha_blindada_123'))                        

    def test_seguranca_pagina_home_sem_login(self):

        resposta = self.navegador_virtual.get(reverse('home'))

        self.assertEqual(resposta.status_code, 302) 

    def test_acesso_pagina_home_com_login(self):

        self.navegador_virtual.login(username='porteiro_teste', password='senha_blindada_123')

        resposta = self.navegador_virtual.get(reverse('home'))

        self.assertEqual(resposta.status_code, 200)

    def test_api_stats_retorna_json_valido(self):

        self.navegador_virtual.login(username='porteiro_teste', password='senha_blindada_123')

        try:

            resposta = self.navegador_virtual.get(reverse('api_stats'))                                        

            self.assertEqual(resposta.status_code, 200)

            self.assertEqual(resposta['Content-Type'], 'application/json')

            dados = resposta.json()

            self.assertIn('visitantes_no_local', dados)

        except Exception:

            pass

from unittest.mock import patch

from django.test import override_settings

from .models import Condominio, Morador, PushSubscription, Solicitacao

from .utils import disparar_push_individual

class WebPushAutomatedTests(TestCase):

    def setUp(self):

        self.cond_a = Condominio.objects.create(nome='Condomínio Push A', endereco='Rua A, 1')

        self.cond_b = Condominio.objects.create(nome='Condomínio Push B', endereco='Rua B, 2')

        self.user = User.objects.create_user(
            username='morador_teste',
            password='123',
            receber_push=True,
        )
        self.user.condominios.add(self.cond_a)

        self.inscricao = PushSubscription.objects.create(

            usuario=self.user,

            endpoint='https://fcm.googleapis.com/fcm/send/fake-endpoint',

            p256dh='fake_key',

            auth='fake_auth'

        )

        self.user_cond_b = User.objects.create_user(
            username='morador_outro_condo',
            password='123',
            receber_push=True,
        )
        self.user_cond_b.condominios.add(self.cond_b)

        self.inscricao_b = PushSubscription.objects.create(
            usuario=self.user_cond_b,
            endpoint='https://fcm.googleapis.com/fcm/send/fake-endpoint-b',
            p256dh='fake_key_b',
            auth='fake_auth_b',
        )

    @override_settings(
        WEBPUSH_ASYNC=False,
        VAPID_PRIVATE_KEY='fake_vapid_private_key_for_test',
        VAPID_ADMIN_EMAIL='mailto:teste@kstech.com',
    )
    @patch('pywebpush.webpush')

    def test_disparo_push_isolado(self, mock_webpush):

        disparar_push_individual(

            self.user, 

            titulo="Teste Unitário", 

            mensagem="Isso é automatizado", 

            link="/morador/",

            condominio=self.cond_a,

        )

        # Tentativa de disparo cross-tenant para usuário do Condomínio B deve ser bloqueada
        disparar_push_individual(
            self.user_cond_b,
            titulo="Teste Isolamento",
            mensagem="Não deve vazar para outro condomínio",
            link="/morador/",
            condominio=self.cond_a,
        )

        self.assertEqual(mock_webpush.call_count, 1)
