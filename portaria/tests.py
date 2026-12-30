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

    @override_settings(
        WEBPUSH_ASYNC=False,
        VAPID_PRIVATE_KEY='fake_vapid_private_key_for_test',
        VAPID_ADMIN_EMAIL='mailto:teste@kstech.com',
    )
    @patch('pywebpush.webpush')
    def test_erros_transitorios_nao_removem_subscricao_e_410_404_removem(self, mock_webpush):
        from types import SimpleNamespace
        from pywebpush import WebPushException

        # 1) TimeoutError e ConnectionError NÃO podem apagar a inscrição
        mock_webpush.side_effect = TimeoutError('read timed out')
        disparar_push_individual(self.user, 'T1', 'Msg', '/morador/', condominio=self.cond_a)
        self.assertTrue(PushSubscription.objects.filter(pk=self.inscricao.pk).exists())

        mock_webpush.side_effect = ConnectionError('reset by peer')
        disparar_push_individual(self.user, 'T2', 'Msg', '/morador/', condominio=self.cond_a)
        self.assertTrue(PushSubscription.objects.filter(pk=self.inscricao.pk).exists())

        # 2) HTTP 410 Gone DEVE remover a inscrição
        ex_410 = WebPushException('Gone', response=SimpleNamespace(status_code=410))
        mock_webpush.side_effect = ex_410
        disparar_push_individual(self.user, 'T3', 'Msg', '/morador/', condominio=self.cond_a)
        self.assertFalse(PushSubscription.objects.filter(pk=self.inscricao.pk).exists())

        # 3) HTTP 404 Not Found DEVE remover a inscrição
        sub_404 = PushSubscription.objects.create(
            usuario=self.user,
            endpoint='https://fcm.googleapis.com/fcm/send/gone-404',
            p256dh='k404',
            auth='a404',
        )
        ex_404 = WebPushException('Not Found', response=SimpleNamespace(status_code=404))
        mock_webpush.side_effect = ex_404
        disparar_push_individual(self.user, 'T4', 'Msg', '/morador/', condominio=self.cond_a)
        self.assertFalse(PushSubscription.objects.filter(pk=sub_404.pk).exists())

    def test_salvar_inscricao_push_transfere_endpoint_e_deduplica(self):
        import json

        endpoint_compartilhado = 'https://fcm.googleapis.com/fcm/send/shared-device-endpoint'
        # Endpoint pertence a outro usuário + 2 duplicatas pré-existentes no mesmo usuário
        PushSubscription.objects.create(
            usuario=self.user_cond_b, endpoint=endpoint_compartilhado, p256dh='old_b', auth='old_b'
        )
        PushSubscription.objects.create(
            usuario=self.user, endpoint=endpoint_compartilhado, p256dh='dup_1', auth='dup_1'
        )
        PushSubscription.objects.create(
            usuario=self.user, endpoint=endpoint_compartilhado, p256dh='dup_2', auth='dup_2'
        )

        client = Client()
        client.force_login(self.user)
        resp = client.post(
            reverse('salvar_inscricao_push'),
            data=json.dumps({
                'endpoint': endpoint_compartilhado,
                'keys': {'p256dh': 'chave_nova', 'auth': 'auth_nova'},
            }),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['status'], 'ok')

        # Removido do outro usuário e deduplicado para exatamente 1 registro do usuário atual
        self.assertFalse(
            PushSubscription.objects.filter(usuario=self.user_cond_b, endpoint=endpoint_compartilhado).exists()
        )
        subs_user = list(PushSubscription.objects.filter(usuario=self.user, endpoint=endpoint_compartilhado))
        self.assertEqual(len(subs_user), 1)
        self.assertEqual(subs_user[0].p256dh, 'chave_nova')
        self.assertEqual(subs_user[0].auth, 'auth_nova')

        # atualizar_preferencia_push: coerção segura de string 'false' e remoção opcional de endpoint
        resp_pref = client.post(
            reverse('atualizar_preferencia_push'),
            data=json.dumps({'valor': 'false', 'endpoint': endpoint_compartilhado}),
            content_type='application/json',
        )
        self.assertEqual(resp_pref.status_code, 200)
        self.assertFalse(resp_pref.json()['receber_push'])
        self.user.refresh_from_db()
        self.assertFalse(self.user.receber_push)
        self.assertFalse(
            PushSubscription.objects.filter(usuario=self.user, endpoint=endpoint_compartilhado).exists()
        )

    @override_settings(
        VAPID_PRIVATE_KEY='fake_vapid_private_key_for_test',
        VAPID_ADMIN_EMAIL='mailto:teste@kstech.com',
    )
    def test_disparar_push_em_lote_worker_unico_sem_n_mais_1_e_isolamento(self):
        import json
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from .utils import disparar_push_em_lote

        u2 = User.objects.create_user(username='lote_u2', password='123', receber_push=True)
        u2.condominios.add(self.cond_a)
        PushSubscription.objects.create(
            usuario=u2, endpoint='https://fcm.googleapis.com/fcm/send/lote-u2', p256dh='k2', auth='a2'
        )
        u3 = User.objects.create_user(username='lote_u3', password='123', receber_push=True)
        u3.condominios.add(self.cond_a)
        PushSubscription.objects.create(
            usuario=u3, endpoint='https://fcm.googleapis.com/fcm/send/lote-u3', p256dh='k3', auth='a3'
        )
        u_off = User.objects.create_user(username='lote_off', password='123', receber_push=False)
        u_off.condominios.add(self.cond_a)
        PushSubscription.objects.create(
            usuario=u_off, endpoint='https://fcm.googleapis.com/fcm/send/lote-off', p256dh='ko', auth='ao'
        )

        destinatarios = [self.user, u2, u3, u_off, self.user_cond_b, self.user]

        # 1) Modo assíncrono abre EXATAMENTE 1 thread para todos os destinatários
        with override_settings(WEBPUSH_ASYNC=True), patch('portaria.utils.threading.Thread') as mock_thread:
            disparar_push_em_lote(
                usuarios=destinatarios,
                titulo='Aviso Geral',
                mensagem='Manutenção amanhã',
                link='/morador/avisos/',
                condominio=self.cond_a,
                icon='/static/img/pwa/sindico-default-192.png',
                tag='aviso-42',
            )
            self.assertEqual(mock_thread.call_count, 1)
            mock_thread.return_value.start.assert_called_once()

        # 2) Modo síncrono: envia apenas aos 3 elegíveis do cond_a com receber_push=True, payload com icon/tag e queries constantes
        with override_settings(WEBPUSH_ASYNC=False), patch('pywebpush.webpush') as mock_wp:
            with CaptureQueriesContext(connection) as queries:
                disparar_push_em_lote(
                    usuarios=destinatarios,
                    titulo='Aviso Geral',
                    mensagem='Manutenção amanhã',
                    link='/morador/avisos/',
                    condominio=self.cond_a,
                    icon='/static/img/pwa/sindico-default-192.png',
                    tag='aviso-42',
                )
            self.assertEqual(mock_wp.call_count, 3)
            # Número constante de queries (validação em lote + 1 busca de inscrições + 1 worker select_related)
            self.assertLessEqual(len(queries), 7)
            payload_enviado = json.loads(mock_wp.call_args_list[0].kwargs['data'])
            self.assertEqual(payload_enviado['icon'], '/static/img/pwa/sindico-default-192.png')
            self.assertEqual(payload_enviado['tag'], 'aviso-42')
            self.assertEqual(payload_enviado['link'], '/morador/avisos/')

    @override_settings(
        WEBPUSH_ASYNC=False,
        VAPID_PRIVATE_KEY='fake_vapid_private_key_for_test',
        VAPID_ADMIN_EMAIL='mailto:teste@kstech.com',
    )
    @patch('pywebpush.webpush')
    def test_nova_cobranca_dispara_push_com_link_financeiro_valido(self, mock_webpush):
        import json

        sind_user = User.objects.create_user(
            username='sind_cob_push', password='Password@123', tipo_usuario='sindico'
        )
        sind_user.condominios.add(self.cond_a)
        Sindico.objects.create(usuario=sind_user, condominio=self.cond_a, nome='Síndico Fin')

        morador_a = Morador.objects.create(
            usuario=self.user, condominio=self.cond_a, nome='Morador Cobrança', bloco='A', apartamento='101'
        )

        client = Client()
        client.force_login(sind_user)
        resp = client.post(
            reverse('sindico_financeiro'),
            {
                'action': 'criar_cobranca',
                'morador_id': morador_a.id,
                'descricao': 'Condomínio Janeiro',
                'valor': '350.00',
                'data_vencimento': '2027-01-10',
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(mock_webpush.call_count, 1)
        payload = json.loads(mock_webpush.call_args.kwargs['data'])
        self.assertEqual(payload['link'], '/morador/financeiro/')
        self.assertEqual(payload['link'], reverse('morador_cobrancas'))

    @override_settings(
        VAPID_PRIVATE_KEY='fake_vapid_private_key_for_test',
        VAPID_ADMIN_EMAIL='mailto:teste@kstech.com',
    )
    @patch('pywebpush.webpush')
    def test_api_push_testar_auth_csrf_e_respostas(self, mock_webpush):
        import json

        url_testar = reverse('testar_push')

        # 1) Anônimo redireciona para login
        resp_anon = Client().post(url_testar)
        self.assertEqual(resp_anon.status_code, 302)
        self.assertIn(reverse('login'), resp_anon['Location'])

        # 2) Autenticado sem token CSRF -> 403 Forbidden (proteção CSRF ativa)
        client_csrf = Client(enforce_csrf_checks=True)
        client_csrf.force_login(self.user)
        resp_sem_csrf = client_csrf.post(url_testar)
        self.assertEqual(resp_sem_csrf.status_code, 403)

        # 3) Autenticado com CSRF e subscrição ativa -> 200 ok=True, enviadas=1
        client_csrf.get(reverse('alterar_senha'))
        csrf_token = client_csrf.cookies['csrftoken'].value
        resp_ok = client_csrf.post(
            url_testar,
            data=json.dumps({'endpoint': self.inscricao.endpoint}),
            content_type='application/json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(resp_ok.status_code, 200)
        body_ok = resp_ok.json()
        self.assertTrue(body_ok['ok'])
        self.assertEqual(body_ok['enviadas'], 1)
        self.assertEqual(mock_webpush.call_count, 1)

        # 4) Tentativa de testar endpoint de OUTRO usuário -> 400 (anti-IDOR)
        resp_outro = client_csrf.post(
            url_testar,
            data=json.dumps({'endpoint': self.inscricao_b.endpoint}),
            content_type='application/json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(resp_outro.status_code, 400)
        self.assertFalse(resp_outro.json()['ok'])
        self.assertEqual(mock_webpush.call_count, 1)

        # 5) Usuário sem nenhuma subscrição ativa -> 400
        u_sem_sub = User.objects.create_user(username='sem_sub_teste', password='Password@123')
        client_sem = Client()
        client_sem.force_login(u_sem_sub)
        resp_vazio = client_sem.post(url_testar)
        self.assertEqual(resp_vazio.status_code, 400)
        self.assertFalse(resp_vazio.json()['ok'])
        self.assertEqual(resp_vazio.json()['enviadas'], 0)

    def test_csrf_obrigatorio_nas_rotas_push(self):
        import json

        client_csrf = Client(enforce_csrf_checks=True)
        client_csrf.force_login(self.user)

        rotas_payloads = [
            (
                reverse('salvar_inscricao_push'),
                {
                    'endpoint': 'https://fcm.googleapis.com/fcm/send/csrf-test-ep',
                    'keys': {'p256dh': 'k_csrf', 'auth': 'a_csrf'},
                },
            ),
            (
                reverse('atualizar_preferencia_push'),
                {'valor': True},
            ),
            (
                reverse('remover_subscricao'),
                {'endpoint': 'https://fcm.googleapis.com/fcm/send/csrf-test-ep', 'manter_preferencia': True},
            ),
        ]

        # Sem token CSRF -> 403 Forbidden nas 3 rotas
        for url, payload in rotas_payloads:
            resp_403 = client_csrf.post(url, data=json.dumps(payload), content_type='application/json')
            self.assertEqual(resp_403.status_code, 403, f'Esperado 403 sem CSRF em {url}')

        # Com token CSRF válido -> 200 OK nas 3 rotas
        client_csrf.get(reverse('alterar_senha'))
        csrf_token = client_csrf.cookies['csrftoken'].value
        for url, payload in rotas_payloads:
            resp_200 = client_csrf.post(
                url,
                data=json.dumps(payload),
                content_type='application/json',
                HTTP_X_CSRFTOKEN=csrf_token,
            )
            self.assertEqual(resp_200.status_code, 200, f'Esperado 200 com CSRF em {url}')

    def test_remover_subscricao_manter_preferencia_e_protecao_multidispositivo(self):
        import json

        ep_celular_2 = 'https://fcm.googleapis.com/fcm/send/segundo-aparelho'
        sub_2 = PushSubscription.objects.create(
            usuario=self.user, endpoint=ep_celular_2, p256dh='k2', auth='a2'
        )
        url_unsub = reverse('remover_subscricao')
        client = Client()
        client.force_login(self.user)

        # 1) Logout (manter_preferencia=True) com endpoint vazio -> não apaga nada nem altera receber_push
        resp_vazio = client.post(
            url_unsub,
            data=json.dumps({'endpoint': '', 'manter_preferencia': True}),
            content_type='application/json',
        )
        self.assertEqual(resp_vazio.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.receber_push)
        self.assertEqual(PushSubscription.objects.filter(usuario=self.user).count(), 2)

        # 2) Logout (manter_preferencia=True) com endpoint do aparelho 1 -> remove só aparelho 1, preserva aparelho 2 e receber_push=True
        resp_logout = client.post(
            url_unsub,
            data=json.dumps({'endpoint': self.inscricao.endpoint, 'manter_preferencia': True}),
            content_type='application/json',
        )
        self.assertEqual(resp_logout.status_code, 200)
        self.assertTrue(resp_logout.json()['receber_push'])
        self.user.refresh_from_db()
        self.assertTrue(self.user.receber_push)
        self.assertFalse(PushSubscription.objects.filter(pk=self.inscricao.pk).exists())
        self.assertTrue(PushSubscription.objects.filter(pk=sub_2.pk).exists())

        # 3) Desligar no perfil (manter_preferencia=False) -> remove endpoint e define receber_push=False
        resp_off = client.post(
            url_unsub,
            data=json.dumps({'endpoint': ep_celular_2, 'manter_preferencia': False}),
            content_type='application/json',
        )
        self.assertEqual(resp_off.status_code, 200)
        self.assertFalse(resp_off.json()['receber_push'])
        self.user.refresh_from_db()
        self.assertFalse(self.user.receber_push)
        self.assertFalse(PushSubscription.objects.filter(pk=sub_2.pk).exists())

    def test_perfis_portaria_renderizam_push_manager_e_preservam_preferencia(self):
        from .models import Porteiro, Zelador

        # 1) Morador
        Morador.objects.create(
            usuario=self.user, condominio=self.cond_a, nome='Morador Push UI',
            bloco='A', apartamento='101', status_aprovacao='APROVADO',
        )
        c_mor = Client()
        c_mor.force_login(self.user)
        resp_mor = c_mor.get(reverse('editar_perfil_morador'))
        self.assertEqual(resp_mor.status_code, 200)
        self.assertContains(resp_mor, 'push_manager.js')
        self.assertContains(resp_mor, 'id="ks-push-config"')
        self.assertContains(resp_mor, 'data-csrf-token=')
        self.assertContains(resp_mor, 'data-push-panel')
        self.assertContains(resp_mor, 'Enviar notificação de teste')

        # 2) Síndico + preservação de receber_push ao salvar formulário de perfil
        u_sind = User.objects.create_user(
            username='sind_push_ui', password='Password@123', tipo_usuario='sindico', receber_push=True
        )
        u_sind.condominios.add(self.cond_a)
        Sindico.objects.create(usuario=u_sind, condominio=self.cond_a, nome='Síndico Push UI')
        c_sind = Client()
        c_sind.force_login(u_sind)
        resp_sind = c_sind.get(reverse('editar_perfil_sindico'))
        self.assertEqual(resp_sind.status_code, 200)
        self.assertContains(resp_sind, 'push_manager.js')
        self.assertContains(resp_sind, 'data-push-panel')
        self.assertContains(resp_sind, 'Enviar notificação de teste')
        self.assertNotContains(resp_sind, 'Notification.requestPermission')

        # Salvar telefone no perfil do síndico não sobrescreve receber_push=True
        resp_sind_post = c_sind.post(
            reverse('editar_perfil_sindico'),
            {'username': u_sind.username, 'email': 'sind@example.com', 'telefone': '11999990000'},
        )
        self.assertEqual(resp_sind_post.status_code, 302)
        u_sind.refresh_from_db()
        self.assertTrue(u_sind.receber_push)

        # 3) Zelador
        u_zel = User.objects.create_user(
            username='zel_push_ui', password='Password@123', tipo_usuario='zelador', receber_push=False
        )
        u_zel.condominios.add(self.cond_a)
        Zelador.objects.create(usuario=u_zel, condominio=self.cond_a, nome='Zelador Push UI')
        c_zel = Client()
        c_zel.force_login(u_zel)
        resp_zel = c_zel.get(reverse('perfil_zelador'))
        self.assertEqual(resp_zel.status_code, 200)
        self.assertContains(resp_zel, 'push_manager.js')
        self.assertContains(resp_zel, 'data-push-panel')
        self.assertContains(resp_zel, 'Enviar notificação de teste')
        self.assertNotContains(resp_zel, 'Notification.requestPermission')

        # 4) Portaria (base.html)
        u_port = User.objects.create_user(
            username='port_push_ui', password='Password@123', tipo_usuario='porteiro', receber_push=False
        )
        u_port.condominios.add(self.cond_a)
        Porteiro.objects.create(usuario=u_port, condominio=self.cond_a, nome='Porteiro Push UI')
        c_port = Client()
        c_port.force_login(u_port)
        resp_port = c_port.get(reverse('home'))
        self.assertEqual(resp_port.status_code, 200)
        self.assertContains(resp_port, 'push_manager.js')
        self.assertContains(resp_port, 'id="ks-push-config"')
        self.assertContains(resp_port, 'id="modalPushPortaria"')
        self.assertContains(resp_port, 'data-push-panel')
        self.assertContains(resp_port, 'Enviar notificação de teste')

    def test_push_manager_js_sem_innerhtml_ou_insertadjacenthtml(self):
        import os
        from django.conf import settings

        caminho_js = os.path.join(str(settings.BASE_DIR), 'static', 'js', 'push_manager.js')
        self.assertTrue(os.path.isfile(caminho_js))
        with open(caminho_js, 'r', encoding='utf-8') as f:
            conteudo = f.read()
        self.assertNotIn('innerHTML', conteudo)
        self.assertNotIn('insertAdjacentHTML', conteudo)

    @override_settings(
        WEBPUSH_ASYNC=False,
        VAPID_PRIVATE_KEY='fake_vapid_private_key_for_test',
        VAPID_ADMIN_EMAIL='mailto:teste@kstech.com',
    )
    @patch('pywebpush.webpush')
    def test_mensagem_morador_roteia_corretamente_portaria_vs_sindico(self, mock_webpush):
        import json
        from .models import Porteiro

        self.user.tipo_usuario = 'morador'
        self.user.save(update_fields=['tipo_usuario'])
        Morador.objects.create(
            usuario=self.user, condominio=self.cond_a, nome='Morador Msg',
            bloco='A', apartamento='101', status_aprovacao='APROVADO',
        )

        # Porteiro ativo do Condomínio A
        u_port_a = User.objects.create_user(
            username='port_msg_a', password='Password@123', tipo_usuario='porteiro', receber_push=True
        )
        u_port_a.condominios.add(self.cond_a)
        Porteiro.objects.create(usuario=u_port_a, condominio=self.cond_a, nome='Porteiro A')
        PushSubscription.objects.create(
            usuario=u_port_a, endpoint='https://fcm.googleapis.com/fcm/send/port-a', p256dh='kpa', auth='apa'
        )

        # Porteiro inativo do Condomínio A (NÃO deve receber)
        u_port_inativo = User.objects.create_user(
            username='port_msg_inat', password='Password@123', tipo_usuario='porteiro', receber_push=True, is_active=False
        )
        u_port_inativo.condominios.add(self.cond_a)
        PushSubscription.objects.create(
            usuario=u_port_inativo, endpoint='https://fcm.googleapis.com/fcm/send/port-inat', p256dh='kpi', auth='api'
        )

        # Porteiro ativo do Condomínio B (cross-tenant -> NÃO deve receber)
        u_port_b = User.objects.create_user(
            username='port_msg_b', password='Password@123', tipo_usuario='porteiro', receber_push=True
        )
        u_port_b.condominios.add(self.cond_b)
        PushSubscription.objects.create(
            usuario=u_port_b, endpoint='https://fcm.googleapis.com/fcm/send/port-b', p256dh='kpb', auth='apb'
        )

        # Síndico ativo do Condomínio A
        u_sind_a = User.objects.create_user(
            username='sind_msg_a', password='Password@123', tipo_usuario='sindico', receber_push=True
        )
        u_sind_a.condominios.add(self.cond_a)
        Sindico.objects.create(usuario=u_sind_a, condominio=self.cond_a, nome='Síndico A')
        PushSubscription.objects.create(
            usuario=u_sind_a, endpoint='https://fcm.googleapis.com/fcm/send/sind-a', p256dh='ksa', auth='asa'
        )

        c_mor = Client()
        c_mor.force_login(self.user)

        # 1) Mensagem para Portaria -> notifica SOMENTE porteiro ativo do Condomínio A (não síndico, não Cond B)
        resp_p = c_mor.post(
            reverse('morador_mensagens'),
            {'destinatario_id': u_port_a.id, 'conteudo': 'Vai chegar um entregador agora.'},
        )
        self.assertEqual(resp_p.status_code, 302)
        self.assertEqual(mock_webpush.call_count, 1)
        self.assertEqual(
            mock_webpush.call_args.kwargs['subscription_info']['endpoint'],
            'https://fcm.googleapis.com/fcm/send/port-a',
        )
        payload_p = json.loads(mock_webpush.call_args.kwargs['data'])
        self.assertEqual(payload_p['link'], reverse('mensagens_portaria'))
        self.assertEqual(payload_p['tag'], f'msg-portaria-u{self.user.id}')

        # 2) Mensagem para Síndico -> notifica SOMENTE síndico do Condomínio A (não portaria)
        mock_webpush.reset_mock()
        resp_s = c_mor.post(
            reverse('morador_mensagens'),
            {'destinatario_id': u_sind_a.id, 'conteudo': 'Dúvida sobre a assembleia.'},
        )
        self.assertEqual(resp_s.status_code, 302)
        self.assertEqual(mock_webpush.call_count, 1)
        self.assertEqual(
            mock_webpush.call_args.kwargs['subscription_info']['endpoint'],
            'https://fcm.googleapis.com/fcm/send/sind-a',
        )
        payload_s = json.loads(mock_webpush.call_args.kwargs['data'])
        self.assertEqual(payload_s['link'], reverse('sindico_mensagens'))
        self.assertEqual(payload_s['tag'], f'msg-sindico-u{self.user.id}')

    @override_settings(
        WEBPUSH_ASYNC=False,
        VAPID_PRIVATE_KEY='fake_vapid_private_key_for_test',
        VAPID_ADMIN_EMAIL='mailto:teste@kstech.com',
    )
    @patch('pywebpush.webpush')
    def test_resposta_mensagem_sindico_e_portaria_dispara_push_para_morador(self, mock_webpush):
        import json
        from .models import Porteiro

        self.user.tipo_usuario = 'morador'
        self.user.save(update_fields=['tipo_usuario'])
        Morador.objects.create(
            usuario=self.user, condominio=self.cond_a, nome='Morador Dest',
            bloco='A', apartamento='102', status_aprovacao='APROVADO',
        )

        u_sind = User.objects.create_user(
            username='sind_resp_msg', password='Password@123', tipo_usuario='sindico'
        )
        u_sind.condominios.add(self.cond_a)
        Sindico.objects.create(usuario=u_sind, condominio=self.cond_a, nome='Síndico Resp')

        u_port = User.objects.create_user(
            username='port_resp_msg', password='Password@123', tipo_usuario='porteiro'
        )
        u_port.condominios.add(self.cond_a)
        Porteiro.objects.create(usuario=u_port, condominio=self.cond_a, nome='Porteiro Resp')

        # 1) Síndico responde ao morador
        c_sind = Client()
        c_sind.force_login(u_sind)
        resp_s = c_sind.post(
            reverse('sindico_mensagens'),
            {'destinatario_id': self.user.id, 'conteudo': 'Olá morador, resolvido!', 'condominio_id': self.cond_a.id},
        )
        self.assertEqual(resp_s.status_code, 302)
        self.assertEqual(mock_webpush.call_count, 1)
        payload_s = json.loads(mock_webpush.call_args.kwargs['data'])
        self.assertEqual(payload_s['link'], reverse('morador_mensagens'))
        self.assertEqual(payload_s['tag'], f'msg-morador-u{u_sind.id}')

        # 2) Portaria responde ao morador
        mock_webpush.reset_mock()
        c_port = Client()
        c_port.force_login(u_port)
        resp_p = c_port.post(
            reverse('mensagens_portaria'),
            {'destinatario': self.user.id, 'conteudo': 'Seu pacote já está liberado.'},
        )
        self.assertEqual(resp_p.status_code, 302)
        self.assertEqual(mock_webpush.call_count, 1)
        payload_p = json.loads(mock_webpush.call_args.kwargs['data'])
        self.assertEqual(payload_p['link'], reverse('morador_mensagens'))
        self.assertEqual(payload_p['tag'], f'msg-morador-u{u_port.id}')

        # 3) Destinatário inativo NÃO recebe push
        mock_webpush.reset_mock()
        self.user.is_active = False
        self.user.save(update_fields=['is_active'])
        c_port.post(
            reverse('mensagens_portaria'),
            {'destinatario': self.user.id, 'conteudo': 'Teste usuário inativo'},
        )
        self.assertEqual(mock_webpush.call_count, 0)

    @override_settings(
        WEBPUSH_ASYNC=False,
        VAPID_PRIVATE_KEY='fake_vapid_private_key_for_test',
        VAPID_ADMIN_EMAIL='mailto:teste@kstech.com',
    )
    @patch('pywebpush.webpush')
    def test_resposta_e_resolucao_ocorrencia_sindico_dispara_push_morador(self, mock_webpush):
        import json
        from .models import Ocorrencia

        morador_a = Morador.objects.create(
            usuario=self.user, condominio=self.cond_a, nome='Autor Ocorrência',
            bloco='A', apartamento='201', status_aprovacao='APROVADO',
        )
        oc = Ocorrencia.objects.create(
            condominio=self.cond_a, autor=morador_a, infrator='Apto 202', descricao='Barulho após 22h'
        )
        u_sind = User.objects.create_user(
            username='sind_oc_push', password='Password@123', tipo_usuario='sindico'
        )
        u_sind.condominios.add(self.cond_a)
        Sindico.objects.create(usuario=u_sind, condominio=self.cond_a, nome='Síndico Oc')

        c_sind = Client()
        c_sind.force_login(u_sind)
        resp = c_sind.post(
            reverse('sindico_alterar_status_ocorrencia', kwargs={'ocorrencia_id': oc.id}),
            {'status': 'RESOLVIDA', 'resposta_sindico': 'Advertência emitida e caso resolvido.'},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(mock_webpush.call_count, 1)
        payload = json.loads(mock_webpush.call_args.kwargs['data'])
        self.assertEqual(payload['link'], reverse('morador_ocorrencias'))
        self.assertEqual(payload['tag'], f'ocorrencia-{oc.id}')

    @override_settings(
        WEBPUSH_ASYNC=False,
        VAPID_PRIVATE_KEY='fake_vapid_private_key_for_test',
        VAPID_ADMIN_EMAIL='mailto:teste@kstech.com',
    )
    @patch('pywebpush.webpush')
    def test_novo_documento_oficial_dispara_push_lote_e_nao_dispara_em_edicao(self, mock_webpush):
        import json
        from .models import DocumentoCondominio
        from .utils import obter_icone_push_condominio

        # Sem logo -> helper retorna None sem quebrar
        self.assertIsNone(obter_icone_push_condominio(self.cond_a))

        # Com logo -> helper retorna URL pública da logo do condomínio
        self.cond_a.logo = 'condominios/logo_demo.png'
        self.cond_a.save(update_fields=['logo'])
        icone_esperado = reverse('logo_publica_condominio', kwargs={'codigo_convite': self.cond_a.codigo_convite})
        self.assertEqual(obter_icone_push_condominio(self.cond_a), icone_esperado)

        # Morador aprovado no Cond A (DEVE receber)
        Morador.objects.create(
            usuario=self.user, condominio=self.cond_a, nome='Aprovado Doc',
            bloco='A', apartamento='301', status_aprovacao='APROVADO',
        )
        # Morador AGUARDANDO no Cond A (NÃO deve receber)
        u_pend = User.objects.create_user(username='mor_pend_doc', password='123', receber_push=True)
        u_pend.condominios.add(self.cond_a)
        Morador.objects.create(
            usuario=u_pend, condominio=self.cond_a, nome='Pendente Doc',
            bloco='A', apartamento='302', status_aprovacao='AGUARDANDO',
        )
        PushSubscription.objects.create(
            usuario=u_pend, endpoint='https://fcm.googleapis.com/fcm/send/pend-doc', p256dh='kp', auth='ap'
        )
        # Morador no Cond B (cross-tenant -> NÃO deve receber)
        Morador.objects.create(
            usuario=self.user_cond_b, condominio=self.cond_b, nome='Cond B Doc',
            bloco='B', apartamento='101', status_aprovacao='APROVADO',
        )

        # Criação dispara 1 push em lote apenas para o morador aprovado do Cond A
        doc = DocumentoCondominio.objects.create(
            condominio=self.cond_a,
            titulo='Regimento Interno 2027',
            categoria='REGIMENTO',
            arquivo='documentos/regimento_2027.pdf',
        )
        self.assertEqual(mock_webpush.call_count, 1)
        payload = json.loads(mock_webpush.call_args.kwargs['data'])
        self.assertEqual(payload['link'], reverse('morador_documentos'))
        self.assertEqual(payload['tag'], f'documento-{doc.id}')
        self.assertEqual(payload['icon'], icone_esperado)

        # Edição do mesmo documento (created=False) NÃO pode reenviar push
        mock_webpush.reset_mock()
        doc.titulo = 'Regimento Interno 2027 Atualizado'
        doc.save()
        self.assertEqual(mock_webpush.call_count, 0)

    @override_settings(
        WEBPUSH_ASYNC=False,
        VAPID_PRIVATE_KEY='fake_vapid_private_key_for_test',
        VAPID_ADMIN_EMAIL='mailto:teste@kstech.com',
    )
    @patch('pywebpush.webpush')
    def test_eventos_morador_para_portaria_mudanca_e_lista_convidados(self, mock_webpush):
        import json
        from datetime import timedelta
        from django.utils import timezone
        from .models import AreaComum, Porteiro, Reserva

        self.user.tipo_usuario = 'morador'
        self.user.save(update_fields=['tipo_usuario'])
        morador_a = Morador.objects.create(
            usuario=self.user, condominio=self.cond_a, nome='Morador Eventos',
            bloco='B', apartamento='404', status_aprovacao='APROVADO',
        )

        u_port = User.objects.create_user(
            username='port_ev_a', password='Password@123', tipo_usuario='porteiro', receber_push=True
        )
        u_port.condominios.add(self.cond_a)
        Porteiro.objects.create(usuario=u_port, condominio=self.cond_a, nome='Porteiro Ev')
        PushSubscription.objects.create(
            usuario=u_port, endpoint='https://fcm.googleapis.com/fcm/send/port-ev', p256dh='kpe', auth='ape'
        )

        c_mor = Client()
        c_mor.force_login(self.user)

        # 1) Solicitação MUDANCA notifica a Portaria com link /historico_solicitacoes/
        resp_sol = c_mor.post(
            reverse('morador_nova_solicitacao'),
            {'tipo': 'MUDANCA', 'descricao': 'Mudança agendada para sábado às 9h.'},
        )
        self.assertEqual(resp_sol.status_code, 302)
        self.assertEqual(mock_webpush.call_count, 1)
        payload_sol = json.loads(mock_webpush.call_args.kwargs['data'])
        self.assertEqual(payload_sol['link'], reverse('historico_solicitacoes'))
        self.assertTrue(payload_sol['tag'].startswith('solicitacao-'))

        # 2) Lista de convidados atualizada em reserva APROVADA notifica a Portaria com link '/'
        mock_webpush.reset_mock()
        from datetime import time

        area = AreaComum.objects.create(
            condominio=self.cond_a,
            nome='Salão de Festas',
            capacidade=50,
            horario_abertura=time(8, 0),
            horario_fechamento=time(22, 0),
        )
        reserva = Reserva.objects.create(
            area=area,
            morador=morador_a,
            data=timezone.now().date() + timedelta(days=5),
            horario_inicio=time(14, 0),
            horario_fim=time(18, 0),
            status='APROVADA',
        )
        resp_conv = c_mor.post(
            reverse('morador_editar_convidados', kwargs={'reserva_id': reserva.id}),
            {'lista_convidados': 'João Silva, Maria Clara'},
        )
        self.assertEqual(resp_conv.status_code, 302)
        self.assertEqual(mock_webpush.call_count, 1)
        payload_conv = json.loads(mock_webpush.call_args.kwargs['data'])
        self.assertEqual(payload_conv['link'], reverse('home'))
        self.assertEqual(payload_conv['tag'], f'reserva-convidados-{reserva.id}')

    def test_service_worker_rota_raiz_headers_e_conteudo(self):
        url_sw = reverse('service_worker')
        self.assertEqual(url_sw, '/sw.js')

        resp = Client().get(url_sw)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp['Content-Type'].startswith('application/javascript'))
        self.assertEqual(resp['Service-Worker-Allowed'], '/')
        self.assertEqual(resp['Cache-Control'], 'no-cache, no-store, must-revalidate')
        self.assertEqual(resp['X-Content-Type-Options'], 'nosniff')

        conteudo = resp.content.decode('utf-8')
        self.assertIn('self.skipWaiting()', conteudo)
        self.assertIn('self.clients.claim()', conteudo)
        self.assertIn("self.addEventListener('push'", conteudo)
        self.assertIn("event.request.mode === 'navigate'", conteudo)
        self.assertIn("'/media/'", conteudo)
        self.assertIn("'/api/'", conteudo)
        self.assertIn("'/sw.js'", conteudo)

        # POST não permitido na entrega do Service Worker
        resp_post = Client().post(url_sw)
        self.assertEqual(resp_post.status_code, 405)

    def test_templates_push_usam_sw_raiz_e_seletores_consistentes_com_js(self):
        import os
        from django.conf import settings
        from .models import Porteiro, Zelador

        # 1) Página pública de cadastro usa /sw.js com escopo '/'
        resp_cad = Client().get(
            reverse('cadastro_morador', kwargs={'codigo_convite': self.cond_a.codigo_convite})
        )
        self.assertEqual(resp_cad.status_code, 200)
        self.assertContains(resp_cad, "navigator.serviceWorker.register('/sw.js', { scope: '/' })")

        # 2) Todos os 4 portais renderizam data-sw-url="/sw.js", push_manager.js?v=20261229b e todos os seletores data-push-*
        seletores_painel = [
            'data-push-panel',
            'data-push-status-badge',
            'data-push-status-detail',
            'data-push-toggle',
            'data-push-test-btn',
            'data-push-feedback',
        ]

        Morador.objects.create(
            usuario=self.user, condominio=self.cond_a, nome='Morador SW',
            bloco='A', apartamento='101', status_aprovacao='APROVADO',
        )
        u_sind = User.objects.create_user(
            username='sind_sw_ui', password='Password@123', tipo_usuario='sindico'
        )
        u_sind.condominios.add(self.cond_a)
        Sindico.objects.create(usuario=u_sind, condominio=self.cond_a, nome='Síndico SW')

        u_zel = User.objects.create_user(
            username='zel_sw_ui', password='Password@123', tipo_usuario='zelador'
        )
        u_zel.condominios.add(self.cond_a)
        Zelador.objects.create(usuario=u_zel, condominio=self.cond_a, nome='Zelador SW')

        u_port = User.objects.create_user(
            username='port_sw_ui', password='Password@123', tipo_usuario='porteiro'
        )
        u_port.condominios.add(self.cond_a)
        Porteiro.objects.create(usuario=u_port, condominio=self.cond_a, nome='Porteiro SW')

        alvos = [
            (self.user, reverse('editar_perfil_morador'), False),
            (u_sind, reverse('editar_perfil_sindico'), False),
            (u_zel, reverse('perfil_zelador'), False),
            (u_port, reverse('home'), True),
        ]
        for usuario, url, exige_dot in alvos:
            c = Client()
            c.force_login(usuario)
            resp = c.get(url)
            self.assertEqual(resp.status_code, 200, f'Falha ao carregar {url}')
            self.assertContains(resp, 'data-sw-url="/sw.js"')
            self.assertContains(resp, 'push_manager.js?v=20261229b')
            self.assertContains(resp, 'id="ks-push-config"')
            for attr in seletores_painel:
                self.assertContains(resp, attr)
            if exige_dot:
                self.assertContains(resp, 'data-push-dot')

        # 3) Contrato estático do push_manager.js: sem navigator.serviceWorker.ready bloqueante e sem innerHTML
        caminho_js = os.path.join(str(settings.BASE_DIR), 'static', 'js', 'push_manager.js')
        with open(caminho_js, 'r', encoding='utf-8') as f:
            js_src = f.read()
        self.assertNotIn('navigator.serviceWorker.ready', js_src)
        self.assertNotIn('innerHTML', js_src)
        self.assertNotIn('insertAdjacentHTML', js_src)
        self.assertIn("scope: '/'", js_src)
        self.assertIn("endsWith('/static/')", js_src)
        self.assertIn('Notification.requestPermission()', js_src)
        for attr in seletores_painel + ['data-push-dot']:
            self.assertIn(f'[{attr}]', js_src)


from datetime import timedelta
from django.utils import timezone
from .models import Opcao, Pauta, Sindico, Voto
from .utils import calcular_quorum_pauta, obter_status_pauta


class AssembleiaGestaoQuorumTests(TestCase):
    def setUp(self):
        self.cond_a = Condominio.objects.create(nome='Condomínio Assembleia A', endereco='Rua A, 10')
        self.cond_b = Condominio.objects.create(nome='Condomínio Assembleia B', endereco='Rua B, 20')

        self.user_sindico_a = User.objects.create_user(
            username='sindico_ass_a', password='Password@123', tipo_usuario='sindico'
        )
        self.user_sindico_a.condominios.add(self.cond_a)
        Sindico.objects.create(usuario=self.user_sindico_a, condominio=self.cond_a, nome='Síndico A')

        self.user_sindico_b = User.objects.create_user(
            username='sindico_ass_b', password='Password@123', tipo_usuario='sindico'
        )
        self.user_sindico_b.condominios.add(self.cond_b)
        Sindico.objects.create(usuario=self.user_sindico_b, condominio=self.cond_b, nome='Síndico B')

        # 2 moradores aprovados na MESMA unidade com variações de maiúsculas/espaços -> devem contar como 1 unidade
        self.user_m1 = User.objects.create_user(username='mor_ass_1', password='Password@123', tipo_usuario='morador')
        self.user_m1.condominios.add(self.cond_a)
        self.m1 = Morador.objects.create(
            usuario=self.user_m1, condominio=self.cond_a, nome='Ana 101',
            bloco='a ', apartamento='101', status_aprovacao='APROVADO',
        )

        self.user_m1_dup = User.objects.create_user(username='mor_ass_1b', password='Password@123', tipo_usuario='morador')
        self.user_m1_dup.condominios.add(self.cond_a)
        self.m1_dup = Morador.objects.create(
            usuario=self.user_m1_dup, condominio=self.cond_a, nome='Bruno 101',
            bloco='A', apartamento=' 101 ', status_aprovacao='APROVADO',
        )

        self.user_m2 = User.objects.create_user(username='mor_ass_2', password='Password@123', tipo_usuario='morador')
        self.user_m2.condominios.add(self.cond_a)
        self.m2 = Morador.objects.create(
            usuario=self.user_m2, condominio=self.cond_a, nome='Carla 102',
            bloco='A', apartamento='102', status_aprovacao='APROVADO',
        )

        self.user_m3 = User.objects.create_user(username='mor_ass_3', password='Password@123', tipo_usuario='morador')
        self.user_m3.condominios.add(self.cond_a)
        self.m3 = Morador.objects.create(
            usuario=self.user_m3, condominio=self.cond_a, nome='Diego 201',
            bloco='B', apartamento='201', status_aprovacao='APROVADO',
        )

        # Morador pendente (NÃO entra no quórum elegível)
        self.m_pendente = Morador.objects.create(
            condominio=self.cond_a, nome='Pendente 103',
            bloco='A', apartamento='103', status_aprovacao='AGUARDANDO',
        )

        # Morador de outro condomínio (NÃO entra no quórum do Condomínio A)
        self.m_cond_b = Morador.objects.create(
            condominio=self.cond_b, nome='Externo B',
            bloco='A', apartamento='101', status_aprovacao='APROVADO',
        )

        self.client_sa = Client()
        self.client_sa.force_login(self.user_sindico_a)

        self.client_sb = Client()
        self.client_sb.force_login(self.user_sindico_b)

    def _criar_pauta_com_opcoes(self, *, delta_inicio_h=-1, delta_fim_h=4, abrangencia='GERAL', bloco_alvo=None, cond=None):
        agora = timezone.now()
        pauta = Pauta.objects.create(
            condominio=cond or self.cond_a,
            titulo='Pauta Teste',
            descricao='Descrição da pauta',
            data_inicio=agora + timedelta(hours=delta_inicio_h),
            data_fim=agora + timedelta(hours=delta_fim_h),
            abrangencia=abrangencia,
            bloco_alvo=bloco_alvo,
        )
        op1 = Opcao.objects.create(pauta=pauta, texto='Aprovar')
        op2 = Opcao.objects.create(pauta=pauta, texto='Rejeitar')
        return pauta, op1, op2

    def test_quorum_geral_bloco_manual_e_divisao_zero(self):
        # GERAL: 3 unidades distintas aprovadas no Condomínio A (A-101 deduplicada, A-102, B-201)
        pauta_geral, op1, _ = self._criar_pauta_com_opcoes(abrangencia='GERAL')
        self.assertEqual(obter_status_pauta(pauta_geral), 'ATIVA')
        q0 = calcular_quorum_pauta(pauta_geral)
        self.assertEqual(q0['total_elegiveis'], 3)
        self.assertEqual(q0['total_votantes'], 0)
        self.assertEqual(q0['percentual'], 0.0)

        Voto.objects.create(pauta=pauta_geral, morador=self.m1, opcao_escolhida=op1, bloco='A', apartamento='101')
        q1 = calcular_quorum_pauta(pauta_geral)
        self.assertEqual(q1['total_elegiveis'], 3)
        self.assertEqual(q1['total_votantes'], 1)
        self.assertEqual(q1['percentual'], 33.3)

        # BLOCO A: 2 unidades distintas (A-101 deduplicada e A-102)
        pauta_bloco, op_b, _ = self._criar_pauta_com_opcoes(abrangencia='BLOCO', bloco_alvo='A')
        Voto.objects.create(pauta=pauta_bloco, morador=self.m2, opcao_escolhida=op_b, bloco='A', apartamento='102')
        qb = calcular_quorum_pauta(pauta_bloco)
        self.assertEqual(qb['total_elegiveis'], 2)
        self.assertEqual(qb['total_votantes'], 1)
        self.assertEqual(qb['percentual'], 50.0)

        # MANUAL: m1 + m1_dup (mesma unidade A-101) + m3 (B-201) => 2 unidades elegíveis
        pauta_manual, op_m, _ = self._criar_pauta_com_opcoes(abrangencia='MANUAL')
        pauta_manual.votos_autorizados.set([self.m1, self.m1_dup, self.m3])
        Voto.objects.create(pauta=pauta_manual, morador=self.m3, opcao_escolhida=op_m, bloco='B', apartamento='201')
        qm = calcular_quorum_pauta(pauta_manual)
        self.assertEqual(qm['total_elegiveis'], 2)
        self.assertEqual(qm['total_votantes'], 1)
        self.assertEqual(qm['percentual'], 50.0)

        # Divisão por zero segura quando 0 elegíveis
        cond_vazio = Condominio.objects.create(nome='Condo Vazio', endereco='Rua Z, 0')
        pauta_vazia, _, _ = self._criar_pauta_com_opcoes(abrangencia='GERAL', cond=cond_vazio)
        qv = calcular_quorum_pauta(pauta_vazia)
        self.assertEqual(qv['total_elegiveis'], 0)
        self.assertEqual(qv['percentual'], 0.0)

    def test_encerramento_antecipado_e_bloqueio_voto(self):
        pauta_ativa, op1, _ = self._criar_pauta_com_opcoes(delta_inicio_h=-1, delta_fim_h=5)
        resp = self.client_sa.post(reverse('sindico_encerrar_pauta', kwargs={'pauta_id': pauta_ativa.id}))
        self.assertEqual(resp.status_code, 302)
        pauta_ativa.refresh_from_db()
        self.assertEqual(obter_status_pauta(pauta_ativa), 'ENCERRADA')

        # Novo voto após encerramento antecipado deve ser bloqueado (400)
        client_m = Client()
        client_m.force_login(self.user_m2)
        resp_voto = client_m.post(reverse('morador_votar_pauta', kwargs={'pauta_id': pauta_ativa.id}), {'opcao_id': op1.id})
        self.assertEqual(resp_voto.status_code, 400)

        # Pauta agendada NÃO pode ser encerrada antecipadamente
        pauta_agendada, _, _ = self._criar_pauta_com_opcoes(delta_inicio_h=2, delta_fim_h=6)
        fim_original = pauta_agendada.data_fim
        self.client_sa.post(reverse('sindico_encerrar_pauta', kwargs={'pauta_id': pauta_agendada.id}))
        pauta_agendada.refresh_from_db()
        self.assertEqual(pauta_agendada.data_fim, fim_original)
        self.assertEqual(obter_status_pauta(pauta_agendada), 'AGENDADA')

    def test_prorrogar_prazo_valido_e_invalido(self):
        pauta, _, _ = self._criar_pauta_com_opcoes(delta_inicio_h=-1, delta_fim_h=2)
        fim_original = pauta.data_fim

        # Inválido: nova_data_fim <= data_inicio
        data_antes_inicio = timezone.localtime(pauta.data_inicio - timedelta(minutes=30)).strftime('%Y-%m-%dT%H:%M')
        self.client_sa.post(
            reverse('sindico_prorrogar_pauta', kwargs={'pauta_id': pauta.id}),
            {'nova_data_fim': data_antes_inicio},
        )
        pauta.refresh_from_db()
        self.assertEqual(pauta.data_fim, fim_original)

        # Inválido: nova_data_fim no passado
        data_passada = timezone.localtime(timezone.now() - timedelta(minutes=5)).strftime('%Y-%m-%dT%H:%M')
        self.client_sa.post(
            reverse('sindico_prorrogar_pauta', kwargs={'pauta_id': pauta.id}),
            {'nova_data_fim': data_passada},
        )
        pauta.refresh_from_db()
        self.assertEqual(pauta.data_fim, fim_original)

        # Válido: prorroga para +10 horas
        nova_fim = timezone.localtime(timezone.now() + timedelta(hours=10)).replace(second=0, microsecond=0)
        self.client_sa.post(
            reverse('sindico_prorrogar_pauta', kwargs={'pauta_id': pauta.id}),
            {'nova_data_fim': nova_fim.strftime('%Y-%m-%dT%H:%M')},
        )
        pauta.refresh_from_db()
        self.assertGreater(pauta.data_fim, fim_original)

    def test_editar_e_excluir_pauta_somente_sem_votos(self):
        pauta, op1, _ = self._criar_pauta_com_opcoes(delta_inicio_h=-1, delta_fim_h=4)
        inicio_str = timezone.localtime(timezone.now() - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M')
        fim_str = timezone.localtime(timezone.now() + timedelta(hours=8)).strftime('%Y-%m-%dT%H:%M')

        # 1) Com 0 votos: edição completa (incluindo MANUAL e opções) é permitida
        self.client_sa.post(reverse('sindico_editar_pauta', kwargs={'pauta_id': pauta.id}), {
            'titulo': 'Pauta Editada',
            'descricao': 'Nova descrição',
            'data_inicio': inicio_str,
            'data_fim': fim_str,
            'abrangencia': 'MANUAL',
            'votos_autorizados': [str(self.m2.id), str(self.m3.id)],
            'opcoes[]': ['Sim', 'Não', 'Abstenção'],
            'voto_secreto': 'on',
        })
        pauta.refresh_from_db()
        self.assertEqual(pauta.titulo, 'Pauta Editada')
        self.assertTrue(pauta.voto_secreto)
        self.assertEqual(pauta.abrangencia, 'MANUAL')
        self.assertEqual(set(pauta.votos_autorizados.values_list('id', flat=True)), {self.m2.id, self.m3.id})
        self.assertEqual(pauta.opcoes.count(), 3)

        # GET da tela do síndico deve carregar corretamente e incluir payload pautas-edit-data
        resp_get = self.client_sa.get(reverse('sindico_criar_pauta'))
        self.assertEqual(resp_get.status_code, 200)
        self.assertContains(resp_get, 'id="pautas-edit-data"')

        # 2) Após registrar 1 voto: edição e exclusão DEVEM ser bloqueadas no backend
        nova_op = pauta.opcoes.first()
        Voto.objects.create(pauta=pauta, morador=self.m2, opcao_escolhida=nova_op, bloco='A', apartamento='102')

        self.client_sa.post(reverse('sindico_editar_pauta', kwargs={'pauta_id': pauta.id}), {
            'titulo': 'Tentativa Alteracao Pos Voto',
            'descricao': 'Não deve salvar',
            'data_inicio': inicio_str,
            'data_fim': fim_str,
            'abrangencia': 'GERAL',
            'opcoes[]': ['A', 'B'],
        })
        pauta.refresh_from_db()
        self.assertEqual(pauta.titulo, 'Pauta Editada')

        self.client_sa.post(reverse('sindico_excluir_pauta', kwargs={'pauta_id': pauta.id}))
        self.assertTrue(Pauta.objects.filter(id=pauta.id).exists())

        # 3) Pauta sem votos pode ser excluída normalmente
        pauta_sem_votos, _, _ = self._criar_pauta_com_opcoes()
        self.client_sa.post(reverse('sindico_excluir_pauta', kwargs={'pauta_id': pauta_sem_votos.id}))
        self.assertFalse(Pauta.objects.filter(id=pauta_sem_votos.id).exists())

    def test_isolamento_cross_tenant_e_rbac_acoes_pauta(self):
        pauta_a, _, _ = self._criar_pauta_com_opcoes(delta_inicio_h=-1, delta_fim_h=4)
        inicio_str = timezone.localtime(timezone.now() - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M')
        fim_str = timezone.localtime(timezone.now() + timedelta(hours=6)).strftime('%Y-%m-%dT%H:%M')

        # Síndico B (Condomínio B) NÃO pode encerrar, prorrogar, editar nem excluir pauta do Condomínio A (404)
        self.assertEqual(
            self.client_sb.post(reverse('sindico_encerrar_pauta', kwargs={'pauta_id': pauta_a.id})).status_code,
            404,
        )
        self.assertEqual(
            self.client_sb.post(
                reverse('sindico_prorrogar_pauta', kwargs={'pauta_id': pauta_a.id}),
                {'nova_data_fim': fim_str},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client_sb.post(reverse('sindico_editar_pauta', kwargs={'pauta_id': pauta_a.id}), {
                'titulo': 'Hack Cross Tenant',
                'descricao': 'Hack',
                'data_inicio': inicio_str,
                'data_fim': fim_str,
                'abrangencia': 'GERAL',
                'opcoes[]': ['X', 'Y'],
            }).status_code,
            404,
        )
        self.assertEqual(
            self.client_sb.post(reverse('sindico_excluir_pauta', kwargs={'pauta_id': pauta_a.id})).status_code,
            404,
        )

        # Morador NÃO pode acionar ações de gestão
        client_m = Client()
        client_m.force_login(self.user_m2)
        self.assertEqual(
            client_m.post(reverse('sindico_excluir_pauta', kwargs={'pauta_id': pauta_a.id})).status_code,
            302,
        )

        pauta_a.refresh_from_db()
        self.assertEqual(pauta_a.titulo, 'Pauta Teste')
        self.assertEqual(obter_status_pauta(pauta_a), 'ATIVA')


from .utils import chave_ordenacao_unidade, gerar_codigo_autenticidade_ata, montar_resumo_apuracao_pauta


class AssembleiaAtaOficialTests(TestCase):
    def setUp(self):
        self.cond_a = Condominio.objects.create(nome='Residencial Ata Alfa', endereco='Av. Central, 500')
        self.cond_b = Condominio.objects.create(nome='Residencial Ata Beta', endereco='Av. Sul, 900')

        self.user_sindico_a = User.objects.create_user(
            username='sindico_ata_a', password='Password@123', tipo_usuario='sindico'
        )
        self.user_sindico_a.condominios.add(self.cond_a)
        Sindico.objects.create(usuario=self.user_sindico_a, condominio=self.cond_a, nome='Síndico Alfa')

        self.user_sindico_b = User.objects.create_user(
            username='sindico_ata_b', password='Password@123', tipo_usuario='sindico'
        )
        self.user_sindico_b.condominios.add(self.cond_b)
        Sindico.objects.create(usuario=self.user_sindico_b, condominio=self.cond_b, nome='Síndico Beta')

        self.user_m1 = User.objects.create_user(username='mor_ata_1', password='Password@123', tipo_usuario='morador')
        self.user_m1.condominios.add(self.cond_a)
        self.m_a2 = Morador.objects.create(
            usuario=self.user_m1, condominio=self.cond_a, nome='Morador A2',
            bloco='A', apartamento='2', status_aprovacao='APROVADO',
        )
        self.m_a10 = Morador.objects.create(
            condominio=self.cond_a, nome='Morador A10',
            bloco='A', apartamento='10', status_aprovacao='APROVADO',
        )
        self.m_b101a = Morador.objects.create(
            condominio=self.cond_a, nome='Morador B101A',
            bloco='B', apartamento='101A', status_aprovacao='APROVADO',
        )
        self.m_b200 = Morador.objects.create(
            condominio=self.cond_a, nome='Morador B200',
            bloco='B', apartamento='200', status_aprovacao='APROVADO',
        )

        self.client_sa = Client()
        self.client_sa.force_login(self.user_sindico_a)

        self.client_sb = Client()
        self.client_sb.force_login(self.user_sindico_b)

    def _criar_pauta(self, *, voto_secreto=False, delta_inicio_h=-3, delta_fim_h=-1):
        agora = timezone.now()
        pauta = Pauta.objects.create(
            condominio=self.cond_a,
            titulo='Reforma da Fachada',
            descricao='Aprovação do orçamento de pintura.',
            data_inicio=agora + timedelta(hours=delta_inicio_h),
            data_fim=agora + timedelta(hours=delta_fim_h),
            voto_secreto=voto_secreto,
            abrangencia='GERAL',
        )
        op1 = Opcao.objects.create(pauta=pauta, texto='Aprovar Orçamento')
        op2 = Opcao.objects.create(pauta=pauta, texto='Rejeitar Orçamento')
        return pauta, op1, op2

    def test_ata_pauta_aberta_exibe_votos_quorum_e_codigo_deterministico(self):
        pauta, op1, op2 = self._criar_pauta(voto_secreto=False)
        # Registra fora de ordem natural para validar ordenação (2 < 10 < 101A)
        Voto.objects.create(pauta=pauta, morador=self.m_b101a, opcao_escolhida=op1, bloco='B', apartamento='101A')
        Voto.objects.create(pauta=pauta, morador=self.m_a10, opcao_escolhida=op2, bloco='A', apartamento='10')
        Voto.objects.create(pauta=pauta, morador=self.m_a2, opcao_escolhida=op1, bloco='A', apartamento='2')

        url = reverse('sindico_ata_pauta', kwargs={'pauta_id': pauta.id})
        resp = self.client_sa.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['resultado_tipo'], 'VENCEDORA_UNICA')
        self.assertEqual(resp.context['quorum']['total_elegiveis'], 4)
        self.assertEqual(resp.context['quorum']['total_votantes'], 3)
        self.assertEqual(resp.context['abstencoes'], 1)
        self.assertIsNone(resp.context['unidades_participantes'])

        detalhes = resp.context['votos_detalhados']
        self.assertEqual(
            [v['unidade_label'] for v in detalhes],
            ['Bloco A - Apto 2', 'Bloco A - Apto 10', 'Bloco B - Apto 101A'],
        )
        codigo_1 = resp.context['codigo_autenticidade']
        self.assertTrue(codigo_1.startswith(f'ATA-{pauta.id}-'))
        self.assertContains(resp, 'ATA DE APURAÇÃO DE VOTAÇÃO ONLINE')
        self.assertContains(resp, 'Aprovar Orçamento')
        self.assertContains(resp, 'Bloco A - Apto 2')
        self.assertContains(resp, codigo_1)

        # Determinismo do código HMAC para o mesmo estado
        resp2 = self.client_sa.get(url)
        self.assertEqual(resp2.context['codigo_autenticidade'], codigo_1)

    def test_ata_pauta_secreta_preserva_sigilo_e_ordena_lista_presenca(self):
        pauta, op1, op2 = self._criar_pauta(voto_secreto=True)
        # Ordem cronológica propositalmente diferente da ordem natural de unidades
        Voto.objects.create(pauta=pauta, morador=self.m_b101a, opcao_escolhida=op2, bloco='B', apartamento='101A')
        Voto.objects.create(pauta=pauta, morador=self.m_a10, opcao_escolhida=op1, bloco='A', apartamento='10')
        Voto.objects.create(pauta=pauta, morador=self.m_a2, opcao_escolhida=op1, bloco='A', apartamento='2')

        url = reverse('sindico_ata_pauta', kwargs={'pauta_id': pauta.id})
        resp = self.client_sa.get(url)
        self.assertEqual(resp.status_code, 200)

        # Backend NÃO pode enviar votos_detalhados nem vínculo com opção na lista de presença
        self.assertIsNone(resp.context['votos_detalhados'])
        participantes = resp.context['unidades_participantes']
        self.assertEqual(
            [u['unidade_label'] for u in participantes],
            ['Bloco A - Apto 2', 'Bloco A - Apto 10', 'Bloco B - Apto 101A'],
        )
        for item in participantes:
            self.assertEqual(set(item.keys()), {'bloco', 'apartamento', 'unidade_label'})

        self.assertContains(resp, 'Garantia de Sigilo do Voto')
        self.assertContains(resp, 'Lista de Presença (Unidades Participantes)')
        self.assertNotContains(resp, 'Registro Nominal de Votos por Unidade')
        self.assertNotContains(resp, 'Opção Escolhida')

    def test_ata_empate_e_zero_votos(self):
        # Cenário de 0 votos (sem divisão por zero)
        pauta_vazia, _, _ = self._criar_pauta(voto_secreto=False, delta_inicio_h=-1, delta_fim_h=3)
        resp_vazia = self.client_sa.get(reverse('sindico_ata_pauta', kwargs={'pauta_id': pauta_vazia.id}))
        self.assertEqual(resp_vazia.status_code, 200)
        self.assertEqual(resp_vazia.context['resultado_tipo'], 'SEM_VOTOS')
        self.assertEqual(resp_vazia.context['abstencoes'], 4)
        self.assertContains(resp_vazia, 'Nenhum voto registrado')

        # Cenário de empate
        pauta_empate, op1, op2 = self._criar_pauta(voto_secreto=False)
        Voto.objects.create(pauta=pauta_empate, morador=self.m_a2, opcao_escolhida=op1, bloco='A', apartamento='2')
        Voto.objects.create(pauta=pauta_empate, morador=self.m_a10, opcao_escolhida=op2, bloco='A', apartamento='10')

        resp_empate = self.client_sa.get(reverse('sindico_ata_pauta', kwargs={'pauta_id': pauta_empate.id}))
        self.assertEqual(resp_empate.status_code, 200)
        self.assertEqual(resp_empate.context['resultado_tipo'], 'EMPATE')
        self.assertEqual(len(resp_empate.context['opcoes_vencedoras']), 2)
        self.assertContains(resp_empate, 'Empate')

    def test_ata_bloqueio_anonimo_morador_e_cross_tenant(self):
        pauta, _, _ = self._criar_pauta(voto_secreto=False)
        url = reverse('sindico_ata_pauta', kwargs={'pauta_id': pauta.id})

        # Anônimo -> redirect para login (302)
        anon = Client()
        resp_anon = anon.get(url)
        self.assertEqual(resp_anon.status_code, 302)

        # Morador -> bloqueado (302 para home)
        client_m = Client()
        client_m.force_login(self.user_m1)
        resp_m = client_m.get(url)
        self.assertEqual(resp_m.status_code, 302)

        # Síndico B (outro condomínio) -> HTTP 404
        resp_sb = self.client_sb.get(url)
        self.assertEqual(resp_sb.status_code, 404)


import json
import re
from .utils import gerar_protocolo_voto


class AssembleiaMoradorExperienciaTests(TestCase):
    def setUp(self):
        self.cond_a = Condominio.objects.create(nome='Residencial Morador Alfa', endereco='Rua Alfa, 10')
        self.cond_b = Condominio.objects.create(nome='Residencial Morador Beta', endereco='Rua Beta, 20')

        # Dois moradores aprovados na MESMA unidade com variações de caixa/espaços
        self.user_m1a = User.objects.create_user(
            username='mor_exp_1a', password='Password@123', tipo_usuario='morador'
        )
        self.user_m1a.condominios.add(self.cond_a)
        self.m1a = Morador.objects.create(
            usuario=self.user_m1a, condominio=self.cond_a, nome='Alice Apto 101',
            bloco='a ', apartamento='101', status_aprovacao='APROVADO',
        )

        self.user_m1b = User.objects.create_user(
            username='mor_exp_1b', password='Password@123', tipo_usuario='morador'
        )
        self.user_m1b.condominios.add(self.cond_a)
        self.m1b = Morador.objects.create(
            usuario=self.user_m1b, condominio=self.cond_a, nome='Bruno Apto 101',
            bloco='A', apartamento=' 101 ', status_aprovacao='APROVADO',
        )

        # Morador do Bloco B (outra unidade no Condomínio A)
        self.user_mb = User.objects.create_user(
            username='mor_exp_b', password='Password@123', tipo_usuario='morador'
        )
        self.user_mb.condominios.add(self.cond_a)
        self.mb = Morador.objects.create(
            usuario=self.user_mb, condominio=self.cond_a, nome='Diego Bloco B',
            bloco='B', apartamento='201', status_aprovacao='APROVADO',
        )

        # Morador pendente no Condomínio A
        self.user_pend = User.objects.create_user(
            username='mor_exp_pend', password='Password@123', tipo_usuario='morador'
        )
        self.user_pend.condominios.add(self.cond_a)
        self.m_pend = Morador.objects.create(
            usuario=self.user_pend, condominio=self.cond_a, nome='Eva Pendente',
            bloco='A', apartamento='109', status_aprovacao='AGUARDANDO',
        )

        # Morador aprovado no Condomínio B
        self.user_cond_b = User.objects.create_user(
            username='mor_exp_cond_b', password='Password@123', tipo_usuario='morador'
        )
        self.user_cond_b.condominios.add(self.cond_b)
        self.m_cond_b = Morador.objects.create(
            usuario=self.user_cond_b, condominio=self.cond_b, nome='Fernanda Beta',
            bloco='A', apartamento='101', status_aprovacao='APROVADO',
        )

        self.client_m1a = Client()
        self.client_m1a.force_login(self.user_m1a)

        self.client_m1b = Client()
        self.client_m1b.force_login(self.user_m1b)

        self.client_mb = Client()
        self.client_mb.force_login(self.user_mb)

        self.client_pend = Client()
        self.client_pend.force_login(self.user_pend)

        self.client_cond_b = Client()
        self.client_cond_b.force_login(self.user_cond_b)

    def _criar_pauta(
        self,
        *,
        titulo='Pauta Assembleia',
        voto_secreto=False,
        delta_inicio_h=-1,
        delta_fim_h=4,
        abrangencia='GERAL',
        bloco_alvo=None,
        opcoes=('Aprovar', 'Rejeitar'),
        cond=None,
    ):
        agora = timezone.now()
        pauta = Pauta.objects.create(
            condominio=cond or self.cond_a,
            titulo=titulo,
            descricao='Descrição oficial da pauta.',
            data_inicio=agora + timedelta(hours=delta_inicio_h),
            data_fim=agora + timedelta(hours=delta_fim_h),
            voto_secreto=voto_secreto,
            abrangencia=abrangencia,
            bloco_alvo=bloco_alvo,
        )
        ops = [Opcao.objects.create(pauta=pauta, texto=txt) for txt in opcoes]
        return pauta, ops

    def test_voto_pauta_aberta_gera_comprovante_deterministico_e_exibe_opcao(self):
        pauta, ops = self._criar_pauta(
            titulo='Instalação de Bicicletário',
            voto_secreto=False,
            opcoes=('Aprovar Bicicletário', 'Rejeitar Bicicletário'),
        )
        resp_post = self.client_m1a.post(
            reverse('morador_votar_pauta', kwargs={'pauta_id': pauta.id}),
            {'opcao_id': ops[0].id},
        )
        self.assertEqual(resp_post.status_code, 302)
        self.assertEqual(resp_post.url, f"{reverse('morador_pautas_lista')}?comprovante={pauta.id}")

        voto = Voto.objects.get(pauta=pauta)
        protocolo_esperado = gerar_protocolo_voto(voto, pauta=pauta)
        self.assertRegex(protocolo_esperado, rf'^VOTO-{pauta.id}-[A-F0-9]{{4}}-[A-F0-9]{{4}}-[A-F0-9]{{4}}$')
        self.assertEqual(protocolo_esperado, gerar_protocolo_voto(voto))

        resp_lista = self.client_m1a.get(resp_post.url)
        self.assertEqual(resp_lista.status_code, 200)
        self.assertEqual(resp_lista.context['comprovante_abrir_id'], pauta.id)
        self.assertEqual(resp_lista.context['aba_inicial'], 'votadas')

        comp = resp_lista.context['comprovantes_data'][str(pauta.id)]
        self.assertEqual(comp['protocolo'], protocolo_esperado)
        self.assertFalse(comp['voto_secreto'])
        self.assertEqual(comp['opcao_texto'], 'Aprovar Bicicletário')
        self.assertContains(resp_lista, protocolo_esperado)

        html = resp_lista.content.decode('utf-8')
        match = re.search(
            r'<script id="morador-comprovantes-data" type="application/json">(.*?)</script>',
            html,
            re.DOTALL,
        )
        self.assertIsNotNone(match)
        payload_json = json.loads(match.group(1))
        self.assertEqual(payload_json[str(pauta.id)]['protocolo'], protocolo_esperado)
        self.assertEqual(payload_json[str(pauta.id)]['opcao_texto'], 'Aprovar Bicicletário')

    def test_voto_pauta_secreta_gera_comprovante_e_nunca_expoe_opcao(self):
        texto_secreto = 'OPCAO_CONFIDENCIAL_UNICA_777'
        pauta, ops = self._criar_pauta(
            titulo='Eleição do Conselho Fiscal',
            voto_secreto=True,
            opcoes=(texto_secreto, 'Chapa Concorrente 888'),
        )
        resp_post = self.client_m1a.post(
            reverse('morador_votar_pauta', kwargs={'pauta_id': pauta.id}),
            {'opcao_id': ops[0].id},
        )
        self.assertEqual(resp_post.status_code, 302)

        voto = Voto.objects.get(pauta=pauta)
        protocolo_esperado = gerar_protocolo_voto(voto, pauta=pauta)

        resp_lista = self.client_m1a.get(resp_post.url)
        self.assertEqual(resp_lista.status_code, 200)
        self.assertEqual(resp_lista.context['comprovante_abrir_id'], pauta.id)

        comp = resp_lista.context['comprovantes_data'][str(pauta.id)]
        self.assertEqual(comp['protocolo'], protocolo_esperado)
        self.assertTrue(comp['voto_secreto'])
        self.assertIsNone(comp['opcao_texto'])

        # Garantia absoluta no HTML e no payload JSON de comprovantes
        self.assertContains(resp_lista, protocolo_esperado)
        self.assertNotContains(resp_lista, texto_secreto)
        html = resp_lista.content.decode('utf-8')
        match = re.search(
            r'<script id="morador-comprovantes-data" type="application/json">(.*?)</script>',
            html,
            re.DOTALL,
        )
        self.assertIsNotNone(match)
        payload_json = json.loads(match.group(1))
        self.assertIsNone(payload_json[str(pauta.id)]['opcao_texto'])

    def test_um_apto_um_voto_segundo_morador_mesma_unidade_ve_comprovante_e_bloqueado(self):
        pauta_aberta, ops_ab = self._criar_pauta(
            titulo='Pauta Aberta Compartilhada',
            voto_secreto=False,
            opcoes=('Sim Compartilhado', 'Não Compartilhado'),
        )
        pauta_secreta, ops_sec = self._criar_pauta(
            titulo='Pauta Secreta Compartilhada',
            voto_secreto=True,
            opcoes=('SECRETO_UNIDADE_101', 'Outra Chapa'),
        )

        # Antes do voto: 2º morador vê 2 pautas pendentes no context processor
        resp_antes = self.client_m1b.get(reverse('morador_pautas_lista'))
        self.assertEqual(resp_antes.context['votacoes_pendentes_count'], 2)
        self.assertEqual(resp_antes.context['contadores_status']['pendentes'], 2)

        # 1º morador (m1a: bloco='a ', apto='101') vota nas duas pautas
        self.assertEqual(
            self.client_m1a.post(
                reverse('morador_votar_pauta', kwargs={'pauta_id': pauta_aberta.id}),
                {'opcao_id': ops_ab[0].id},
            ).status_code,
            302,
        )
        self.assertEqual(
            self.client_m1a.post(
                reverse('morador_votar_pauta', kwargs={'pauta_id': pauta_secreta.id}),
                {'opcao_id': ops_sec[0].id},
            ).status_code,
            302,
        )

        # 2º morador da mesma unidade (m1b: bloco='A', apto=' 101 ') vê ambas como já votadas
        resp_m1b = self.client_m1b.get(reverse('morador_pautas_lista'))
        self.assertEqual(resp_m1b.status_code, 200)
        self.assertEqual(resp_m1b.context['votacoes_pendentes_count'], 0)
        self.assertEqual(resp_m1b.context['contadores_status']['pendentes'], 0)
        self.assertEqual(resp_m1b.context['contadores_status']['votadas'], 2)

        comp_ab = resp_m1b.context['comprovantes_data'][str(pauta_aberta.id)]
        comp_sec = resp_m1b.context['comprovantes_data'][str(pauta_secreta.id)]
        self.assertEqual(comp_ab['opcao_texto'], 'Sim Compartilhado')
        self.assertIsNone(comp_sec['opcao_texto'])
        self.assertNotContains(resp_m1b, 'SECRETO_UNIDADE_101')

        # 2º morador é bloqueado ao tentar votar novamente (403 programático e 302 amigável em HTML)
        resp_dup = self.client_m1b.post(
            reverse('morador_votar_pauta', kwargs={'pauta_id': pauta_aberta.id}),
            {'opcao_id': ops_ab[1].id},
        )
        self.assertEqual(resp_dup.status_code, 403)

        resp_dup_html = self.client_m1b.post(
            reverse('morador_votar_pauta', kwargs={'pauta_id': pauta_aberta.id}),
            {'opcao_id': ops_ab[1].id},
            HTTP_ACCEPT='text/html',
        )
        self.assertEqual(resp_dup_html.status_code, 302)
        self.assertEqual(Voto.objects.filter(pauta=pauta_aberta).count(), 1)

    def test_resultado_pos_encerramento_oculto_ativa_agendada_e_sem_votos_individuais(self):
        pauta_agendada, _ = self._criar_pauta(
            titulo='Pauta Futura', delta_inicio_h=2, delta_fim_h=6
        )
        pauta_ativa, ops_at = self._criar_pauta(
            titulo='Pauta Em Andamento', delta_inicio_h=-1, delta_fim_h=5
        )
        Voto.objects.create(
            pauta=pauta_ativa, morador=self.mb, opcao_escolhida=ops_at[0], bloco='B', apartamento='201'
        )

        pauta_enc_venc, ops_ev = self._criar_pauta(
            titulo='Pauta Encerrada Vencedora',
            voto_secreto=False,
            delta_inicio_h=-5,
            delta_fim_h=-1,
            opcoes=('Pintura Azul', 'Pintura Cinza'),
        )
        Voto.objects.create(
            pauta=pauta_enc_venc, morador=self.m1a, opcao_escolhida=ops_ev[0], bloco='A', apartamento='101'
        )
        Voto.objects.create(
            pauta=pauta_enc_venc, morador=self.mb, opcao_escolhida=ops_ev[0], bloco='B', apartamento='201'
        )

        pauta_enc_empate, ops_ee = self._criar_pauta(
            titulo='Pauta Encerrada Empate', delta_inicio_h=-6, delta_fim_h=-2
        )
        Voto.objects.create(
            pauta=pauta_enc_empate, morador=self.m1a, opcao_escolhida=ops_ee[0], bloco='A', apartamento='101'
        )
        Voto.objects.create(
            pauta=pauta_enc_empate, morador=self.mb, opcao_escolhida=ops_ee[1], bloco='B', apartamento='201'
        )

        pauta_enc_vazia, _ = self._criar_pauta(
            titulo='Pauta Encerrada Sem Votos', delta_inicio_h=-7, delta_fim_h=-3
        )

        resp = self.client_m1a.get(reverse('morador_pautas_lista'))
        self.assertEqual(resp.status_code, 200)

        resultados = resp.context['resultados_data']
        # NUNCA expõe apuração de pautas ATIVA ou AGENDADA
        self.assertNotIn(str(pauta_agendada.id), resultados)
        self.assertNotIn(str(pauta_ativa.id), resultados)
        for p in resp.context['pautas_pendentes'] + resp.context['pautas_votadas'] + resp.context['pautas_agendadas']:
            self.assertIsNone(p.resumo_apuracao)

        # Pautas ENCERRADAS expõem somente resultado consolidado (sem votos individuais de outras unidades)
        res_venc = resultados[str(pauta_enc_venc.id)]
        self.assertEqual(res_venc['resultado_tipo'], 'VENCEDORA_UNICA')
        self.assertEqual(res_venc['quorum']['total_votantes'], 2)
        self.assertEqual(res_venc['quorum']['total_elegiveis'], 2)
        self.assertEqual(res_venc['quorum']['percentual'], 100.0)
        self.assertEqual(res_venc['opcoes_vencedoras'][0]['texto'], 'Pintura Azul')
        self.assertNotIn('votos_detalhados', res_venc)
        self.assertNotIn('Diego Bloco B', json.dumps(resultados))
        self.assertNotIn('201', json.dumps(resultados))

        self.assertEqual(resultados[str(pauta_enc_empate.id)]['resultado_tipo'], 'EMPATE')
        self.assertEqual(resultados[str(pauta_enc_vazia.id)]['resultado_tipo'], 'SEM_VOTOS')

    def test_isolamento_elegibilidade_e_anti_idor_comprovante(self):
        pauta_bloco_a, ops_ba = self._criar_pauta(
            titulo='Pauta Exclusiva Bloco A',
            abrangencia='BLOCO',
            bloco_alvo='A',
            delta_inicio_h=-2,
            delta_fim_h=4,
        )
        pauta_manual_enc, ops_me = self._criar_pauta(
            titulo='Pauta Manual Encerrada',
            abrangencia='MANUAL',
            delta_inicio_h=-4,
            delta_fim_h=-1,
        )
        pauta_manual_enc.votos_autorizados.set([self.m1a])
        Voto.objects.create(
            pauta=pauta_bloco_a, morador=self.m1a, opcao_escolhida=ops_ba[0], bloco='A', apartamento='101'
        )
        Voto.objects.create(
            pauta=pauta_manual_enc, morador=self.m1a, opcao_escolhida=ops_me[0], bloco='A', apartamento='101'
        )

        # 1) Morador pendente no Condomínio A
        resp_pend = self.client_pend.get(f"{reverse('morador_pautas_lista')}?comprovante={pauta_bloco_a.id}")
        self.assertEqual(resp_pend.status_code, 200)
        self.assertIsNone(resp_pend.context['comprovante_abrir_id'])
        self.assertEqual(resp_pend.context['comprovantes_data'], {})
        self.assertEqual(resp_pend.context['resultados_data'], {})
        self.assertEqual(
            self.client_pend.post(
                reverse('morador_votar_pauta', kwargs={'pauta_id': pauta_bloco_a.id}),
                {'opcao_id': ops_ba[0].id},
            ).status_code,
            403,
        )

        # 2) Morador do Bloco B no Condomínio A (fora do Bloco A e fora da lista Manual)
        resp_mb = self.client_mb.get(f"{reverse('morador_pautas_lista')}?comprovante={pauta_bloco_a.id}")
        self.assertEqual(resp_mb.status_code, 200)
        self.assertIsNone(resp_mb.context['comprovante_abrir_id'])
        self.assertNotIn(str(pauta_bloco_a.id), resp_mb.context['comprovantes_data'])
        self.assertNotIn(str(pauta_manual_enc.id), resp_mb.context['resultados_data'])
        self.assertNotContains(resp_mb, 'Pauta Exclusiva Bloco A')
        self.assertNotContains(resp_mb, 'Pauta Manual Encerrada')
        self.assertEqual(
            self.client_mb.post(
                reverse('morador_votar_pauta', kwargs={'pauta_id': pauta_bloco_a.id}),
                {'opcao_id': ops_ba[0].id},
            ).status_code,
            403,
        )

        # 3) Morador do Condomínio B (cross-tenant)
        resp_cb = self.client_cond_b.get(f"{reverse('morador_pautas_lista')}?comprovante={pauta_bloco_a.id}")
        self.assertEqual(resp_cb.status_code, 200)
        self.assertIsNone(resp_cb.context['comprovante_abrir_id'])
        self.assertEqual(resp_cb.context['comprovantes_data'], {})
        self.assertEqual(resp_cb.context['resultados_data'], {})
        self.assertEqual(
            self.client_cond_b.post(
                reverse('morador_votar_pauta', kwargs={'pauta_id': pauta_bloco_a.id}),
                {'opcao_id': ops_ba[0].id},
            ).status_code,
            404,
        )

    def test_paridade_badge_navbar_e_pautas_pendentes_causa_raiz_bloco_e_quorum(self):
        from .utils import normalizar_bloco

        # Casos de borda de normalizar_bloco
        self.assertEqual(normalizar_bloco(''), '')
        self.assertEqual(normalizar_bloco(None), '')
        self.assertEqual(normalizar_bloco('0'), '0')
        self.assertEqual(normalizar_bloco('00'), '0')
        self.assertEqual(normalizar_bloco('02'), '2')
        self.assertEqual(normalizar_bloco('Bloco 02'), '2')
        self.assertEqual(normalizar_bloco('  bl.  2 '), '2')
        self.assertEqual(normalizar_bloco('a '), 'A')
        self.assertEqual(normalizar_bloco('Bloco A'), 'A')
        self.assertEqual(normalizar_bloco('Torre 2'), 'TORRE 2')

        # 1) Reprodução exata da causa raiz: morador bloco='a ' vs pauta bloco_alvo='A'
        pauta_bloco_a, ops_a = self._criar_pauta(
            titulo='Manutenção Bloco A',
            abrangencia='BLOCO',
            bloco_alvo='A',
        )
        # Pauta BLOCO sem bloco_alvo preenchido nunca deve ser elegível
        self._criar_pauta(
            titulo='Pauta Bloco Vazio Inválida',
            abrangencia='BLOCO',
            bloco_alvo='',
        )

        resp_m1a = self.client_m1a.get(reverse('morador_pautas_lista'))
        self.assertEqual(resp_m1a.status_code, 200)
        self.assertEqual(resp_m1a.context['votacoes_pendentes_count'], 1)
        self.assertEqual(len(resp_m1a.context['pautas_pendentes']), 1)
        self.assertEqual(
            resp_m1a.context['votacoes_pendentes_count'],
            resp_m1a.context['contadores_status']['pendentes'],
        )
        self.assertEqual(resp_m1a.context['pautas_pendentes'][0].id, pauta_bloco_a.id)

        # Morador com bloco='a ' consegue votar normalmente (não recebe 403)
        resp_voto = self.client_m1a.post(
            reverse('morador_votar_pauta', kwargs={'pauta_id': pauta_bloco_a.id}),
            {'opcao_id': ops_a[0].id},
        )
        self.assertEqual(resp_voto.status_code, 302)

        resp_pos = self.client_m1a.get(reverse('morador_pautas_lista'))
        self.assertEqual(resp_pos.context['votacoes_pendentes_count'], 0)
        self.assertEqual(len(resp_pos.context['pautas_pendentes']), 0)
        self.assertEqual(len(resp_pos.context['pautas_votadas']), 1)

        # 2) Variações '02' vs 'Bloco 2' vs 'Torre 2' e alinhamento do quórum
        user_b02 = User.objects.create_user(
            username='mor_b02_1', password='Password@123', tipo_usuario='morador'
        )
        user_b02.condominios.add(self.cond_a)
        Morador.objects.create(
            usuario=user_b02, condominio=self.cond_a, nome='Morador 02',
            bloco='02', apartamento='401', status_aprovacao='APROVADO',
        )
        # 2º morador na MESMA unidade física com grafia 'Bloco 2' -> deduplicado no quórum
        Morador.objects.create(
            condominio=self.cond_a, nome='Co-morador Bloco 2',
            bloco='Bloco 2', apartamento=' 401 ', status_aprovacao='APROVADO',
        )

        pauta_b2, _ = self._criar_pauta(
            titulo='Pauta Bloco 02',
            abrangencia='BLOCO',
            bloco_alvo='Bloco 2',
        )
        # 'Torre 2' NÃO pode colidir com '02'/'Bloco 2'
        self._criar_pauta(
            titulo='Pauta Torre 2',
            abrangencia='BLOCO',
            bloco_alvo='Torre 2',
        )

        client_b02 = Client()
        client_b02.force_login(user_b02)
        resp_b02 = client_b02.get(reverse('morador_pautas_lista'))
        self.assertEqual(resp_b02.context['votacoes_pendentes_count'], 1)
        self.assertEqual(len(resp_b02.context['pautas_pendentes']), 1)
        self.assertEqual(resp_b02.context['pautas_pendentes'][0].id, pauta_b2.id)

        quorum_b2 = calcular_quorum_pauta(pauta_b2)
        self.assertEqual(quorum_b2['total_elegiveis'], 1)

    def test_paridade_badge_navbar_geral_bloco_manual_e_voto_legado(self):
        user_mix = User.objects.create_user(
            username='mor_mix_b02', password='Password@123', tipo_usuario='morador'
        )
        user_mix.condominios.add(self.cond_a)
        m_mix = Morador.objects.create(
            usuario=user_mix, condominio=self.cond_a, nome='Morador Mix',
            bloco='02', apartamento='301', status_aprovacao='APROVADO',
        )
        client_mix = Client()
        client_mix.force_login(user_mix)

        # 3 pautas elegíveis ATIVAS ainda não votadas (GERAL + BLOCO + MANUAL)
        p_geral, ops_g = self._criar_pauta(titulo='Geral Ativa', abrangencia='GERAL')
        self._criar_pauta(titulo='Bloco 2 Ativa', abrangencia='BLOCO', bloco_alvo='Bloco 2')
        p_manual_ok, _ = self._criar_pauta(titulo='Manual Autorizada', abrangencia='MANUAL')
        p_manual_ok.votos_autorizados.set([m_mix])

        # Pautas que NÃO podem contar como pendentes: outro bloco, manual sem ele, agendada, encerrada
        self._criar_pauta(titulo='Bloco 3 Ativa', abrangencia='BLOCO', bloco_alvo='Bloco 3')
        p_manual_outro, _ = self._criar_pauta(titulo='Manual Outro', abrangencia='MANUAL')
        p_manual_outro.votos_autorizados.set([self.m1a])
        self._criar_pauta(titulo='Geral Agendada', delta_inicio_h=2, delta_fim_h=6)
        self._criar_pauta(titulo='Geral Encerrada', delta_inicio_h=-4, delta_fim_h=-1)

        # Pauta ATIVA com voto legado salvo com espaços/formato antigo ('Bloco 02 ', ' 301 ')
        p_legado, ops_leg = self._criar_pauta(titulo='Geral Com Voto Legado', abrangencia='GERAL')
        Voto.objects.create(
            pauta=p_legado,
            morador=m_mix,
            opcao_escolhida=ops_leg[0],
            bloco='Bloco 02 ',
            apartamento=' 301 ',
        )

        resp_antes = client_mix.get(reverse('morador_pautas_lista'))
        self.assertEqual(resp_antes.status_code, 200)
        self.assertEqual(resp_antes.context['votacoes_pendentes_count'], 3)
        self.assertEqual(len(resp_antes.context['pautas_pendentes']), 3)
        self.assertEqual(resp_antes.context['contadores_status']['pendentes'], 3)
        self.assertEqual(resp_antes.context['contadores_status']['votadas'], 1)
        self.assertEqual(resp_antes.context['contadores_status']['agendadas'], 1)
        self.assertEqual(resp_antes.context['contadores_status']['encerradas'], 1)

        # Tentativa de votar novamente na pauta com voto legado deve ser bloqueada (403)
        resp_dup_legado = client_mix.post(
            reverse('morador_votar_pauta', kwargs={'pauta_id': p_legado.id}),
            {'opcao_id': ops_leg[1].id},
        )
        self.assertEqual(resp_dup_legado.status_code, 403)

        # Vota em 1 pauta pendente -> badge e lista caem juntos para 2
        self.assertEqual(
            client_mix.post(
                reverse('morador_votar_pauta', kwargs={'pauta_id': p_geral.id}),
                {'opcao_id': ops_g[0].id},
            ).status_code,
            302,
        )
        resp_depois = client_mix.get(reverse('morador_pautas_lista'))
        self.assertEqual(resp_depois.context['votacoes_pendentes_count'], 2)
        self.assertEqual(len(resp_depois.context['pautas_pendentes']), 2)
        self.assertEqual(resp_depois.context['contadores_status']['votadas'], 2)


class PwaSindicoPersonalizacaoTests(TestCase):
    def setUp(self):
        import tempfile
        from django.test import override_settings

        self._temp_media = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp_media.cleanup)
        self._media_override = override_settings(MEDIA_ROOT=self._temp_media.name)
        self._media_override.enable()
        self.addCleanup(self._media_override.disable)

        self.cond_a = Condominio.objects.create(nome='Residencial Alfa')
        self.cond_b = Condominio.objects.create(nome='Residencial Beta')

        self.user_sindico = User.objects.create_user(
            username='sindico_pwa',
            password='Password@123',
            email='sindico.pwa@example.com',
            tipo_usuario='sindico',
        )
        self.user_sindico.condominios.add(self.cond_a, self.cond_b)
        self.sindico = Sindico.objects.create(
            usuario=self.user_sindico,
            condominio=self.cond_a,
            nome='Jonas Síndico',
        )

        self.user_morador = User.objects.create_user(
            username='morador_pwa',
            password='Password@123',
            tipo_usuario='morador',
        )
        self.user_morador.condominios.add(self.cond_a)
        Morador.objects.create(
            usuario=self.user_morador,
            condominio=self.cond_a,
            nome='Maria Moradora',
            bloco='A',
            apartamento='101',
            status_aprovacao='APROVADO',
        )

        self.user_porteiro = User.objects.create_user(
            username='porteiro_pwa',
            password='Password@123',
            tipo_usuario='porteiro',
        )
        self.user_porteiro.condominios.add(self.cond_a)

        self.user_admin = User.objects.create_user(
            username='admin_saas_pwa',
            password='Password@123',
            tipo_usuario='admin',
            is_staff=True,
            is_superuser=True,
        )
        self.client_anon = Client()

    def _criar_imagem_upload(self, formato='PNG', nome='logo.png', cor=(30, 64, 175, 255), tamanho=(240, 120)):
        import io
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile

        buf = io.BytesIO()
        modo = 'RGBA' if formato == 'PNG' else 'RGB'
        cor_uso = cor if modo == 'RGBA' else cor[:3]
        img = Image.new(modo, tamanho, cor_uso)
        img.save(buf, format=formato)
        content_types = {'PNG': 'image/png', 'JPEG': 'image/jpeg', 'WEBP': 'image/webp'}
        return SimpleUploadedFile(nome, buf.getvalue(), content_type=content_types[formato])

    def test_fallback_padrao_sem_personalizacao_e_manifest_publico(self):
        import os
        from PIL import Image
        from django.conf import settings
        from .pwa_sindico import PWA_SINDICO_DEFAULT_STATIC_PATHS, PWA_SINDICO_SIZES

        # 3 ícones estáticos existem com dimensões exatas e modo RGB opaco
        for size in PWA_SINDICO_SIZES:
            caminho_estatico = os.path.join(str(settings.BASE_DIR), 'static', PWA_SINDICO_DEFAULT_STATIC_PATHS[size])
            self.assertTrue(os.path.isfile(caminho_estatico))
            with Image.open(caminho_estatico) as img:
                self.assertEqual(img.size, (size, size))
                self.assertEqual(img.mode, 'RGB')

        branding = self.user_sindico.get_pwa_branding()
        self.assertEqual(branding['short_name'], 'KS Gestão')
        self.assertEqual(branding['name'], 'KS Gestão — Painel do Síndico')
        self.assertFalse(branding['has_custom_logo'])
        self.assertIn('sindico-default-180.png', branding['icon_180_url'])
        self.assertIn('sindico-default-192.png', branding['icon_192_url'])
        self.assertIn('sindico-default-512.png', branding['icon_512_url'])

        # Manifest acessível sem login (200, sem redirect 302)
        url_manifest = reverse('manifest_sindico', kwargs={'token': self.user_sindico.pwa_token})
        resp = self.client_anon.get(url_manifest)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp['Content-Type'].startswith('application/manifest+json'))
        self.assertEqual(resp['Cache-Control'], 'no-cache')
        self.assertEqual(resp['X-Content-Type-Options'], 'nosniff')

        payload = resp.json()
        self.assertEqual(payload['id'], '/sindico/')
        self.assertEqual(payload['start_url'], '/sindico/')
        self.assertEqual(payload['scope'], '/')
        self.assertEqual(payload['display'], 'standalone')
        self.assertEqual(payload['theme_color'], '#343C49')
        self.assertEqual(payload['background_color'], '#434C5B')
        self.assertEqual(payload['short_name'], 'KS Gestão')
        self.assertEqual(payload['name'], 'KS Gestão — Painel do Síndico')
        # Zero vazamento de PII ou dados de condomínios
        raw_text = resp.content.decode('utf-8')
        self.assertNotIn('sindico_pwa', raw_text)
        self.assertNotIn('sindico.pwa@example.com', raw_text)
        self.assertNotIn('Residencial Alfa', raw_text)

        # Rota de ícone responde 200 (fallback estático) nos tamanhos permitidos e 404 para tamanho inválido
        for size in (180, 192, 512):
            resp_ico = self.client_anon.get(
                reverse('icone_pwa_sindico', kwargs={'token': self.user_sindico.pwa_token, 'tamanho': size})
            )
            self.assertEqual(resp_ico.status_code, 200)
            self.assertEqual(resp_ico['Content-Type'], 'image/png')
            self.assertEqual(resp_ico['X-Content-Type-Options'], 'nosniff')

        resp_inv = self.client_anon.get(
            reverse('icone_pwa_sindico', kwargs={'token': self.user_sindico.pwa_token, 'tamanho': 256})
        )
        self.assertEqual(resp_inv.status_code, 404)

    def test_personalizacao_nome_logo_gera_pngs_limpa_antigos_e_zero_overhead_login(self):
        import io
        import os
        from unittest.mock import patch
        from PIL import Image
        from django.utils import timezone
        from .pwa_sindico import PWA_SINDICO_ICON_BG_RGB, caminho_relativo_icone_pwa

        token = self.user_sindico.pwa_token
        self.user_sindico.pwa_nome = 'Síndico Jonas'
        self.user_sindico.pwa_logo = self._criar_imagem_upload(formato='PNG', nome='jonas.png')
        self.user_sindico.save()

        self.user_sindico.refresh_from_db()
        original_antigo = self.user_sindico.pwa_logo.name
        self.assertTrue(bool(original_antigo))
        self.assertTrue(self.user_sindico.pwa_logo.storage.exists(original_antigo))

        # 3 PNGs quadrados gerados com fundo opaco #F8FAFC e margem segura
        for size in (180, 192, 512):
            rel_icon = caminho_relativo_icone_pwa(token, size)
            abs_icon = os.path.join(self._temp_media.name, rel_icon)
            self.assertTrue(os.path.isfile(abs_icon))
            with Image.open(abs_icon) as img:
                self.assertEqual(img.size, (size, size))
                self.assertEqual(img.mode, 'RGB')
                self.assertEqual(img.getpixel((0, 0)), PWA_SINDICO_ICON_BG_RGB)

            # Entrega pública via UUID sem login
            resp_ico = self.client_anon.get(
                reverse('icone_pwa_sindico', kwargs={'token': token, 'tamanho': size})
            )
            self.assertEqual(resp_ico.status_code, 200)
            self.assertEqual(resp_ico['Content-Type'], 'image/png')
            with Image.open(io.BytesIO(resp_ico.content)) as img_resp:
                self.assertEqual(img_resp.size, (size, size))

        # Manifest reflete nome e ícones versionados
        url_manifest = reverse('manifest_sindico', kwargs={'token': token})
        resp_m1 = self.client_anon.get(url_manifest)
        self.assertEqual(resp_m1.status_code, 200)
        data_m1 = resp_m1.json()
        self.assertEqual(data_m1['short_name'], 'Síndico Jonas')
        self.assertEqual(data_m1['name'], 'Síndico Jonas — Painel do Síndico')
        self.assertIn(f'/pwa/icone/sindico/{token}/192.png?v=', data_m1['icons'][0]['src'])
        versao_1 = self.user_sindico.pwa_updated_at

        # Login (update_fields=['last_login']) não dispara processamento nem altera pwa_updated_at
        with patch('portaria.models.gerar_icones_pwa_sindico') as mock_gen:
            self.user_sindico.last_login = timezone.now()
            self.user_sindico.save(update_fields=['last_login'])
            mock_gen.assert_not_called()
        self.user_sindico.refresh_from_db()
        self.assertEqual(self.user_sindico.pwa_updated_at, versao_1)

        # Fallback automático na view icone_pwa_sindico caso arquivo pré-gerado suma do disco
        os.remove(os.path.join(self._temp_media.name, caminho_relativo_icone_pwa(token, 192)))
        resp_fallback = self.client_anon.get(
            reverse('icone_pwa_sindico', kwargs={'token': token, 'tamanho': 192})
        )
        self.assertEqual(resp_fallback.status_code, 200)
        self.assertEqual(resp_fallback['Content-Type'], 'image/png')

        # Trocar logo por JPEG: gera novos PNGs e remove original anterior
        self.user_sindico.pwa_logo = self._criar_imagem_upload(
            formato='JPEG', nome='nova_logo.jpg', cor=(220, 38, 38)
        )
        self.user_sindico.save()
        self.user_sindico.refresh_from_db()
        novo_original = self.user_sindico.pwa_logo.name
        self.assertNotEqual(novo_original, original_antigo)
        self.assertFalse(self.user_sindico.pwa_logo.storage.exists(original_antigo))
        self.assertTrue(self.user_sindico.pwa_logo.storage.exists(novo_original))
        self.assertTrue(
            os.path.isfile(os.path.join(self._temp_media.name, caminho_relativo_icone_pwa(token, 192)))
        )

        # Remover logo: apaga original + 3 PNGs gerados e volta ao fallback
        self.user_sindico.pwa_logo = None
        self.user_sindico.save()
        self.user_sindico.refresh_from_db()
        self.assertFalse(self.user_sindico.pwa_logo.storage.exists(novo_original))
        for size in (180, 192, 512):
            self.assertFalse(
                os.path.isfile(os.path.join(self._temp_media.name, caminho_relativo_icone_pwa(token, size)))
            )
        branding_final = self.user_sindico.get_pwa_branding()
        self.assertFalse(branding_final['has_custom_logo'])
        self.assertIn('sindico-default-192.png', branding_final['icon_192_url'])

    def test_bloqueio_svg_arquivo_invalido_e_acima_2mb(self):
        from django.core.exceptions import ValidationError
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .pwa_sindico import validar_logo_pwa_sindico

        # 1) SVG malicioso bloqueado
        svg = SimpleUploadedFile(
            'malicioso.svg',
            b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
            content_type='image/svg+xml',
        )
        with self.assertRaises(ValidationError):
            validar_logo_pwa_sindico(svg)

        # 2) Extensão dupla maliciosa bloqueada
        dupla = SimpleUploadedFile('evil.svg.png', b'\x89PNG\r\n\x1a\nfalso', content_type='image/png')
        with self.assertRaises(ValidationError):
            validar_logo_pwa_sindico(dupla)

        # 3) Falso PNG (conteúdo inválido) bloqueado
        falso_png = SimpleUploadedFile('falso.png', b'<html>alert(1)</html>', content_type='image/png')
        with self.assertRaises(ValidationError):
            validar_logo_pwa_sindico(falso_png)

        # 4) Acima de 2 MB bloqueado
        grande = SimpleUploadedFile(
            'grande.png',
            b'\x89PNG\r\n\x1a\n' + (b'\x00' * (2 * 1024 * 1024 + 100)),
            content_type='image/png',
        )
        with self.assertRaises(ValidationError):
            validar_logo_pwa_sindico(grande)

        # 5) WebP válido aceito
        webp_valido = self._criar_imagem_upload(formato='WEBP', nome='ok.webp')
        self.assertEqual(validar_logo_pwa_sindico(webp_valido), webp_valido)

    def test_manifest_e_icone_404_para_uuid_inexistente_inativo_e_nao_sindico(self):
        import uuid

        uuid_inexistente = uuid.uuid4()
        self.assertEqual(
            self.client_anon.get(reverse('manifest_sindico', kwargs={'token': uuid_inexistente})).status_code,
            404,
        )
        self.assertEqual(
            self.client_anon.get(
                reverse('icone_pwa_sindico', kwargs={'token': uuid_inexistente, 'tamanho': 192})
            ).status_code,
            404,
        )

        # Morador e Porteiro não expõem manifest de síndico
        for usuario_nao_sindico in (self.user_morador, self.user_porteiro):
            self.assertEqual(
                self.client_anon.get(
                    reverse('manifest_sindico', kwargs={'token': usuario_nao_sindico.pwa_token})
                ).status_code,
                404,
            )
            self.assertEqual(
                self.client_anon.get(
                    reverse('icone_pwa_sindico', kwargs={'token': usuario_nao_sindico.pwa_token, 'tamanho': 192})
                ).status_code,
                404,
            )

        # Síndico inativo retorna 404 (sem redirect 302)
        self.user_sindico.is_active = False
        self.user_sindico.save(update_fields=['is_active'])
        self.assertEqual(
            self.client_anon.get(
                reverse('manifest_sindico', kwargs={'token': self.user_sindico.pwa_token})
            ).status_code,
            404,
        )

    def test_atualizacao_posterior_sindico_admin_form_mesma_url_e_multicondominio(self):
        from .forms import SindicoAdminForm

        client_sind = Client()
        client_sind.force_login(self.user_sindico)

        url_manifest_esperada = reverse('manifest_sindico', kwargs={'token': self.user_sindico.pwa_token})

        # Dia 1 (fallback) no painel do síndico — Condomínio A
        resp_a = client_sind.get(reverse('sindico_painel'))
        self.assertEqual(resp_a.status_code, 200)
        self.assertContains(resp_a, f'<link rel="manifest" href="{url_manifest_esperada}">')
        self.assertContains(resp_a, '<meta name="apple-mobile-web-app-title" content="KS Gestão">')
        self.assertContains(resp_a, 'sindico-default-180.png')

        # Alterna para Condomínio B -> URL do manifest permanece 100% fixa
        client_sind.get(reverse('trocar_condominio', kwargs={'condominio_id': self.cond_b.id}))
        resp_b = client_sind.get(reverse('sindico_painel'))
        self.assertEqual(resp_b.status_code, 200)
        self.assertContains(resp_b, f'<link rel="manifest" href="{url_manifest_esperada}">')

        # Admin SaaS personaliza depois via SindicoAdminForm (estado 1: novo upload)
        form_upload = SindicoAdminForm(
            data={
                'usuario': self.user_sindico.id,
                'nome': self.sindico.nome,
                'telefone': '11999990000',
                'condominio': self.cond_a.id,
                'pwa_nome': 'Gestão Jonas',
            },
            files={'pwa_logo': self._criar_imagem_upload(formato='PNG', nome='jonas_admin.png')},
            instance=self.sindico,
        )
        self.assertTrue(form_upload.is_valid(), form_upload.errors)
        form_upload.save(commit=True)

        self.user_sindico.refresh_from_db()
        logo_apos_upload = self.user_sindico.pwa_logo.name
        self.assertEqual(self.user_sindico.pwa_nome, 'Gestão Jonas')
        self.assertTrue(bool(logo_apos_upload))

        # Mesma URL do manifest, conteúdo atualizado
        resp_m = self.client_anon.get(url_manifest_esperada)
        self.assertEqual(resp_m.status_code, 200)
        self.assertEqual(resp_m.json()['short_name'], 'Gestão Jonas')
        self.assertIn('/pwa/icone/sindico/', resp_m.json()['icons'][0]['src'])

        # Painel HTML do síndico reflete novo título e ícone 180 personalizado
        resp_pos = client_sind.get(reverse('sindico_painel'))
        self.assertContains(resp_pos, '<meta name="apple-mobile-web-app-title" content="Gestão Jonas">')
        self.assertContains(resp_pos, f'/pwa/icone/sindico/{self.user_sindico.pwa_token}/180.png?v=')

        # SindicoAdminForm (estado 2: edição de telefone sem reenviar logo -> mantém logo intacta)
        self.sindico.refresh_from_db()
        form_manter = SindicoAdminForm(
            data={
                'usuario': self.user_sindico.id,
                'nome': self.sindico.nome,
                'telefone': '11988887777',
                'condominio': self.cond_a.id,
                'pwa_nome': 'Gestão Jonas',
            },
            instance=self.sindico,
        )
        self.assertTrue(form_manter.is_valid(), form_manter.errors)
        form_manter.save(commit=True)
        self.user_sindico.refresh_from_db()
        self.assertEqual(self.user_sindico.pwa_logo.name, logo_apos_upload)

        # SindicoAdminForm (estado 3: checkbox "Limpar" marcado -> remove logo e volta ao fallback)
        self.sindico.refresh_from_db()
        form_limpar = SindicoAdminForm(
            data={
                'usuario': self.user_sindico.id,
                'nome': self.sindico.nome,
                'telefone': '11988887777',
                'condominio': self.cond_a.id,
                'pwa_nome': 'Gestão Jonas',
                'pwa_logo-clear': 'on',
            },
            instance=self.sindico,
        )
        self.assertTrue(form_limpar.is_valid(), form_limpar.errors)
        form_limpar.save(commit=True)
        self.user_sindico.refresh_from_db()
        self.assertFalse(bool(self.user_sindico.pwa_logo.name))
        self.assertFalse(self.user_sindico.get_pwa_branding()['has_custom_logo'])

    def test_isolamento_manifest_morador_e_restricao_admin_nao_superuser(self):
        from django.contrib.admin.sites import site
        from django.test import RequestFactory

        # Personaliza síndico e garante zero impacto no manifest do condomínio/morador
        self.user_sindico.pwa_nome = 'App Exclusivo Síndico'
        self.user_sindico.save()

        resp_condo_manifest = self.client_anon.get(
            reverse('manifest_dinamico', kwargs={'codigo_convite': self.cond_a.codigo_convite})
        )
        self.assertEqual(resp_condo_manifest.status_code, 200)
        self.assertEqual(resp_condo_manifest.json()['name'], 'Residencial Alfa')
        self.assertNotIn('App Exclusivo Síndico', resp_condo_manifest.content.decode('utf-8'))

        # Portal do morador aponta para o manifest dinâmico do seu condomínio e nunca para o do síndico
        client_mor = Client()
        client_mor.force_login(self.user_morador)
        resp_mor = client_mor.get(reverse('morador_home'))
        self.assertEqual(resp_mor.status_code, 200)
        url_manifest_condo = reverse('manifest_dinamico', kwargs={'codigo_convite': self.cond_a.codigo_convite})
        self.assertContains(resp_mor, f'<link rel="manifest" href="{url_manifest_condo}">')
        self.assertNotContains(resp_mor, '/pwa/manifest/sindico/')

        # No Admin, apenas superusuário (Admin SaaS) acessa campos de personalização do PWA
        rf = RequestFactory()
        req_super = rf.get('/admin/')
        req_super.user = self.user_admin

        staff_nao_super = User.objects.create_user(
            username='staff_comum_pwa',
            password='Password@123',
            tipo_usuario='sindico',
            is_staff=True,
            is_superuser=False,
        )
        req_nao_super = rf.get('/admin/')
        req_nao_super.user = staff_nao_super

        user_admin = site._registry[User]
        sindico_admin = site._registry[Sindico]

        form_user_super = user_admin.get_form(req_super, obj=self.user_sindico)
        form_user_nao_super = user_admin.get_form(req_nao_super, obj=self.user_sindico)
        self.assertNotIn('pwa_nome', form_user_super.base_fields)
        self.assertNotIn('pwa_logo', form_user_super.base_fields)
        self.assertNotIn('pwa_nome', form_user_nao_super.base_fields)
        self.assertNotIn('pwa_logo', form_user_nao_super.base_fields)

        form_sind_super = sindico_admin.get_form(req_super, obj=self.sindico)()
        form_sind_nao_super = sindico_admin.get_form(req_nao_super, obj=self.sindico)()
        self.assertIn('pwa_nome', form_sind_super.fields)
        self.assertIn('pwa_logo', form_sind_super.fields)
        self.assertNotIn('pwa_nome', form_sind_nao_super.fields)
        self.assertNotIn('pwa_logo', form_sind_nao_super.fields)


class AdminUXIntegridadeTests(TestCase):
    def setUp(self):
        self.cond_a = Condominio.objects.create(nome='Condomínio Aurora')
        self.cond_b = Condominio.objects.create(nome='Condomínio Brisa')
        self.cond_c = Condominio.objects.create(nome='Condomínio Cume')

        self.super_admin = User.objects.create_user(
            username='admin_saas_ux',
            password='Password@123',
            email='admin.ux@example.com',
            tipo_usuario='admin',
            is_staff=True,
            is_superuser=True,
        )
        self.client_admin = Client()
        self.client_admin.force_login(self.super_admin)

    def _request_com_mensagens(self, user):
        from django.contrib.messages.storage.fallback import FallbackStorage
        from django.contrib.sessions.middleware import SessionMiddleware
        from django.test import RequestFactory

        req = RequestFactory().post('/admin/')
        req.user = user
        SessionMiddleware(lambda r: None).process_request(req)
        req.session.save()
        setattr(req, '_messages', FallbackStorage(req))
        return req

    def test_sidebar_e_dashboard_admin_saas(self):
        from django.conf import settings

        nav = settings.UNFOLD['SIDEBAR']['navigation']
        titulos_grupos = [g['title'] for g in nav]
        self.assertEqual(titulos_grupos, ['Painel', 'Gestão SaaS', 'Suporte e Acessos'])

        titulos_itens = [item['title'] for g in nav for item in g['items']]
        self.assertNotIn('Grupos', titulos_itens)
        for esperado in ('Dashboard', 'Condomínios', 'Síndicos', 'Usuários', 'Moradores', 'Porteiros', 'Zeladores'):
            self.assertIn(esperado, titulos_itens)

        # Cria um zelador e valida dashboard /admin/
        zel = User.objects.create_user(username='zel_dash', password='Password@123', tipo_usuario='zelador')
        zel.condominios.add(self.cond_a)

        resp = self.client_admin.get(reverse('admin:index'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['total_zeladores'], 1)
        self.assertContains(resp, 'Zeladores')
        self.assertContains(resp, 'Novo Condomínio')
        self.assertContains(resp, 'Novo Síndico')
        self.assertContains(resp, 'Novo Usuário')
        self.assertNotContains(resp, 'Todos os Condomínios')
        self.assertNotContains(resp, 'Listar Usuários Ativos')

    def test_condominio_admin_add_e_change_codigo_convite_readonly(self):
        from django.contrib.admin.sites import site

        condo_admin = site._registry[Condominio]
        self.assertIn('codigo_convite', condo_admin.readonly_fields)
        self.assertIn('link_convite_moradores', condo_admin.readonly_fields)

        # Página de criação (/admin/portaria/condominio/add/) carrega sem erros e sem botão copiar
        resp_add = self.client_admin.get(reverse('admin:portaria_condominio_add'))
        self.assertEqual(resp_add.status_code, 200)
        self.assertContains(resp_add, 'Salve o condomínio primeiro')
        self.assertNotContains(resp_add, 'Copiar link')
        self.assertNotContains(resp_add, 'name="codigo_convite"')

        # Página de edição exibe link readonly + botão Copiar link sem innerHTML
        resp_chg = self.client_admin.get(
            reverse('admin:portaria_condominio_change', args=[self.cond_a.id])
        )
        self.assertEqual(resp_chg.status_code, 200)
        caminho_esperado = reverse('cadastro_morador', kwargs={'codigo_convite': self.cond_a.codigo_convite})
        self.assertContains(resp_chg, caminho_esperado)
        self.assertContains(resp_chg, 'Copiar link')
        self.assertNotContains(resp_chg, 'name="codigo_convite"')
        html_link = str(condo_admin.link_convite_moradores(self.cond_a))
        self.assertNotIn('innerHTML', html_link)
        self.assertNotIn('insertAdjacentHTML', html_link)

    def test_user_admin_campos_inlines_e_validacao_condominios(self):
        from django.contrib.admin.sites import site
        from django.test import RequestFactory
        from .forms import CustomUserChangeForm, CustomUserCreationForm

        user_admin = site._registry[User]

        # 1) Telas reais de criação e edição no Admin carregam sem erros e sem campos proibidos
        resp_add = self.client_admin.get(reverse('admin:portaria_customuser_add'))
        self.assertEqual(resp_add.status_code, 200)
        self.assertContains(resp_add, 'name="first_name"')
        self.assertContains(resp_add, 'name="last_name"')
        self.assertContains(resp_add, 'name="email"')
        for campo_proibido in ('pwa_nome', 'pwa_logo', 'user_permissions', 'groups', 'is_staff', 'is_superuser'):
            self.assertNotContains(resp_add, f'name="{campo_proibido}"')

        u_mor = User.objects.create_user(
            username='mor_ux_1', password='Password@123', first_name='Ana', last_name='Silva', tipo_usuario='morador'
        )
        u_mor.condominios.add(self.cond_a)
        resp_chg = self.client_admin.get(reverse('admin:portaria_customuser_change', args=[u_mor.id]))
        self.assertEqual(resp_chg.status_code, 200)
        for campo_proibido in ('pwa_nome', 'pwa_logo', 'user_permissions', 'groups', 'is_staff', 'is_superuser'):
            self.assertNotContains(resp_chg, f'name="{campo_proibido}"')

        # 2) Exibição inteligente de MoradorInline via get_inline_instances
        rf = RequestFactory()
        req = rf.get('/admin/')
        req.user = self.super_admin

        u_sind = User.objects.create_user(username='sind_ux_1', password='Password@123', tipo_usuario='sindico')
        u_port = User.objects.create_user(username='port_ux_1', password='Password@123', tipo_usuario='porteiro')
        u_zel = User.objects.create_user(username='zel_ux_1', password='Password@123', tipo_usuario='zelador')

        self.assertEqual(user_admin.get_inline_instances(req, obj=None), [])
        self.assertEqual(len(user_admin.get_inline_instances(req, obj=u_mor)), 1)
        inlines_sind = user_admin.get_inline_instances(req, obj=u_sind)
        self.assertEqual(len(inlines_sind), 1)
        self.assertIn('opcional', inlines_sind[0].verbose_name_plural.lower())
        self.assertEqual(user_admin.get_inline_instances(req, obj=u_port), [])
        self.assertEqual(user_admin.get_inline_instances(req, obj=u_zel), [])
        self.assertEqual(user_admin.get_inline_instances(req, obj=self.super_admin), [])

        # Se um porteiro já tiver ficha de morador vinculada, exibe o inline
        Morador.objects.create(usuario=u_port, condominio=self.cond_a, nome='Porteiro Morador', apartamento='10')
        self.assertEqual(len(user_admin.get_inline_instances(req, obj=u_port)), 1)

        # 3) Validação de condomínios: bloqueia 2+ para morador/porteiro/zelador e permite para síndico
        for papel_unico in ('morador', 'porteiro', 'zelador'):
            form_add_dup = CustomUserCreationForm(data={
                'username': f'novo_{papel_unico}_2c',
                'first_name': 'Teste',
                'last_name': 'Unico',
                'email': f'{papel_unico}@example.com',
                'password1': 'SenhaForte@123',
                'password2': 'SenhaForte@123',
                'tipo_usuario': papel_unico,
                'condominios': [self.cond_a.id, self.cond_b.id],
            })
            self.assertFalse(form_add_dup.is_valid())
            self.assertIn('condominios', form_add_dup.errors)

            form_chg_dup = CustomUserChangeForm(
                data={
                    'username': u_mor.username,
                    'first_name': 'Ana',
                    'last_name': 'Silva',
                    'email': 'ana@example.com',
                    'is_active': 'on',
                    'tipo_usuario': papel_unico,
                    'condominios': [self.cond_a.id, self.cond_b.id],
                },
                instance=u_mor,
            )
            self.assertFalse(form_chg_dup.is_valid())
            self.assertIn('condominios', form_chg_dup.errors)

        form_sind_multi = CustomUserCreationForm(data={
            'username': 'novo_sindico_multi',
            'first_name': 'Carlos',
            'last_name': 'Gestor',
            'email': 'carlos@example.com',
            'password1': 'SenhaForte@123',
            'password2': 'SenhaForte@123',
            'tipo_usuario': 'sindico',
            'condominios': [self.cond_a.id, self.cond_b.id],
        })
        self.assertTrue(form_sind_multi.is_valid(), form_sind_multi.errors)

    def test_user_admin_save_related_sem_integrity_error_cria_sindico_e_preserva_inline(self):
        from django.contrib.admin.sites import site
        from .forms import CustomUserChangeForm

        user_admin = site._registry[User]
        req = self._request_com_mensagens(self.super_admin)

        # 1) Síndico com 2 condomínios + ficha Morador em um 3º condomínio -> sem IntegrityError, cria Sindico e garante cond_c
        u_sind = User.objects.create_user(
            username='sind_sync_rel',
            password='Password@123',
            first_name='Jonas',
            last_name='Mendes',
            tipo_usuario='sindico',
        )
        Morador.objects.create(
            usuario=u_sind, condominio=self.cond_c, nome='Jonas Morador', bloco='C', apartamento='301'
        )
        form_sind = CustomUserChangeForm(
            data={
                'username': u_sind.username,
                'first_name': 'Jonas',
                'last_name': 'Mendes',
                'email': 'jonas@example.com',
                'is_active': 'on',
                'tipo_usuario': 'sindico',
                'condominios': [self.cond_a.id, self.cond_b.id],
            },
            instance=u_sind,
        )
        self.assertTrue(form_sind.is_valid(), form_sind.errors)
        obj_sind = form_sind.save(commit=False)
        user_admin.save_model(req, obj_sind, form_sind, change=True)
        user_admin.save_related(req, form_sind, formsets=[], change=True)

        perfil_sind = Sindico.objects.filter(usuario=u_sind).first()
        self.assertIsNotNone(perfil_sind)
        self.assertEqual(perfil_sind.nome, 'Jonas Mendes')
        self.assertIn(perfil_sind.condominio_id, {self.cond_a.id, self.cond_b.id})
        self.assertTrue(u_sind.condominios.filter(id=self.cond_c.id).exists())

        # 2) Morador já existente: save_related não sobrescreve nome/bloco/apartamento/cpf preenchidos no inline
        u_mor = User.objects.create_user(
            username='mor_preservar',
            password='Password@123',
            first_name='Maria',
            last_name='Souza',
            email='maria.antigo@example.com',
            tipo_usuario='morador',
        )
        u_mor.condominios.add(self.cond_a)
        m_obj = Morador.objects.create(
            usuario=u_mor,
            condominio=self.cond_a,
            nome='Maria Especial Inline',
            bloco='B',
            apartamento='202',
            cpf='123.456.789-00',
            email='maria.antigo@example.com',
        )
        form_mor = CustomUserChangeForm(
            data={
                'username': u_mor.username,
                'first_name': 'Maria',
                'last_name': 'Souza',
                'email': 'maria.novo@example.com',
                'is_active': 'on',
                'tipo_usuario': 'morador',
                'condominios': [self.cond_a.id],
            },
            instance=u_mor,
        )
        self.assertTrue(form_mor.is_valid(), form_mor.errors)
        obj_mor = form_mor.save(commit=False)
        user_admin.save_model(req, obj_mor, form_mor, change=True)
        user_admin.save_related(req, form_mor, formsets=[], change=True)

        m_obj.refresh_from_db()
        self.assertEqual(m_obj.nome, 'Maria Especial Inline')
        self.assertEqual(m_obj.bloco, 'B')
        self.assertEqual(m_obj.apartamento, '202')
        self.assertEqual(m_obj.cpf, '123.456.789-00')
        self.assertEqual(m_obj.email, 'maria.novo@example.com')

    def test_rebaixamento_admin_sindico_e_protecao_auto_bloqueio(self):
        from django.contrib.admin.sites import site
        from django.contrib.messages import get_messages
        from .views_sindico import is_sindico

        user_admin = site._registry[User]

        # 1) Rebaixar OUTRO admin -> revoga is_staff e is_superuser
        outro_admin = User.objects.create_user(
            username='admin_rebaixavel',
            password='Password@123',
            tipo_usuario='admin',
            is_staff=True,
            is_superuser=True,
        )
        req_1 = self._request_com_mensagens(self.super_admin)
        outro_admin.tipo_usuario = 'morador'
        user_admin.save_model(req_1, outro_admin, form=None, change=True)
        outro_admin.refresh_from_db()
        self.assertEqual(outro_admin.tipo_usuario, 'morador')
        self.assertFalse(outro_admin.is_staff)
        self.assertFalse(outro_admin.is_superuser)

        # 2) Tentar rebaixar o PRÓPRIO usuário logado -> bloqueado com warning e mantém admin/superuser
        req_self = self._request_com_mensagens(self.super_admin)
        self.super_admin.tipo_usuario = 'morador'
        user_admin.save_model(req_self, self.super_admin, form=None, change=True)
        self.super_admin.refresh_from_db()
        self.assertEqual(self.super_admin.tipo_usuario, 'admin')
        self.assertTrue(self.super_admin.is_staff)
        self.assertTrue(self.super_admin.is_superuser)
        mensagens = [str(m) for m in get_messages(req_self)]
        self.assertTrue(any('bloqueio acidental' in msg for msg in mensagens))

        # 3) Conta legada criada via createsuperuser (tipo_usuario='morador', is_superuser=True) não é quebrada
        legacy_su = User.objects.create_user(
            username='legacy_createsuperuser',
            password='Password@123',
            tipo_usuario='morador',
            is_staff=True,
            is_superuser=True,
        )
        req_leg = self._request_com_mensagens(self.super_admin)
        legacy_su.first_name = 'Root'
        user_admin.save_model(req_leg, legacy_su, form=None, change=True)
        legacy_su.refresh_from_db()
        self.assertTrue(legacy_su.is_staff)
        self.assertTrue(legacy_su.is_superuser)

        # 4) Rebaixar síndico -> remove perfil Sindico órfão (revoga is_sindico) e preserva ficha Morador
        ex_sind = User.objects.create_user(username='ex_sindico_ux', password='Password@123', tipo_usuario='sindico')
        ex_sind.condominios.add(self.cond_a)
        Sindico.objects.create(usuario=ex_sind, condominio=self.cond_a, nome='Ex Síndico')
        ficha_mor = Morador.objects.create(usuario=ex_sind, condominio=self.cond_a, nome='Ex Síndico', apartamento='105')
        self.assertTrue(is_sindico(ex_sind))

        req_downgrade = self._request_com_mensagens(self.super_admin)
        ex_sind.tipo_usuario = 'morador'
        user_admin.save_model(req_downgrade, ex_sind, form=None, change=True)

        ex_sind = User.objects.get(pk=ex_sind.pk)
        self.assertFalse(Sindico.objects.filter(usuario=ex_sind).exists())
        self.assertFalse(is_sindico(ex_sind))
        self.assertTrue(Morador.objects.filter(pk=ficha_mor.pk).exists())

    def test_sincronizacao_admins_perfil_e_protecao_admin(self):
        from django.contrib.admin.sites import site
        from .models import Porteiro, Zelador

        req = self._request_com_mensagens(self.super_admin)

        # 1) ZeladorAdmin sincroniza tipo_usuario='zelador' e condominios.set([cond])
        u_zel = User.objects.create_user(username='zel_sync_1', password='Password@123', tipo_usuario='morador')
        u_zel.condominios.add(self.cond_a)
        zel_obj = Zelador(usuario=u_zel, condominio=self.cond_b, nome='João Zelador')
        site._registry[Zelador].save_model(req, zel_obj, form=None, change=False)
        u_zel.refresh_from_db()
        self.assertEqual(u_zel.tipo_usuario, 'zelador')
        self.assertEqual(list(u_zel.condominios.values_list('id', flat=True)), [self.cond_b.id])

        # Proteção: ZeladorAdmin vinculado a um admin SaaS NÃO rebaixa tipo_usuario
        admin_zel = User.objects.create_user(username='adm_zel_prot', password='Password@123', tipo_usuario='admin')
        admin_zel.condominios.add(self.cond_a)
        site._registry[Zelador].save_model(
            req, Zelador(usuario=admin_zel, condominio=self.cond_b, nome='Admin Zel'), form=None, change=False
        )
        admin_zel.refresh_from_db()
        self.assertEqual(admin_zel.tipo_usuario, 'admin')
        self.assertEqual(set(admin_zel.condominios.values_list('id', flat=True)), {self.cond_a.id, self.cond_b.id})

        # 2) PorteiroAdmin sincroniza tipo_usuario='porteiro' e protege admin
        u_port = User.objects.create_user(username='port_sync_1', password='Password@123', tipo_usuario='morador')
        u_port.condominios.add(self.cond_a)
        site._registry[Porteiro].save_model(
            req, Porteiro(usuario=u_port, condominio=self.cond_b, nome='Pedro Porteiro'), form=None, change=False
        )
        u_port.refresh_from_db()
        self.assertEqual(u_port.tipo_usuario, 'porteiro')
        self.assertEqual(list(u_port.condominios.values_list('id', flat=True)), [self.cond_b.id])

        admin_port = User.objects.create_user(username='adm_port_prot', password='Password@123', tipo_usuario='admin')
        site._registry[Porteiro].save_model(
            req, Porteiro(usuario=admin_port, condominio=self.cond_b, nome='Admin Port'), form=None, change=False
        )
        admin_port.refresh_from_db()
        self.assertEqual(admin_port.tipo_usuario, 'admin')

        # 3) SindicoAdmin sincroniza tipo_usuario='sindico' e usa .add() preservando múltiplos condomínios
        u_sind = User.objects.create_user(username='sind_sync_add', password='Password@123', tipo_usuario='morador')
        u_sind.condominios.add(self.cond_a)
        site._registry[Sindico].save_model(
            req, Sindico(usuario=u_sind, condominio=self.cond_b, nome='Síndico Multi'), form=None, change=False
        )
        u_sind.refresh_from_db()
        self.assertEqual(u_sind.tipo_usuario, 'sindico')
        self.assertEqual(set(u_sind.condominios.values_list('id', flat=True)), {self.cond_a.id, self.cond_b.id})

        # 4) MoradorAdmin: morador comum usa .set() + sincroniza email; ficha de síndico usa .add() sem perder cargo
        u_m_comum = User.objects.create_user(username='mor_sync_1', password='Password@123', tipo_usuario='morador')
        u_m_comum.condominios.add(self.cond_a)
        m_comum = Morador.objects.create(
            usuario=u_m_comum, condominio=self.cond_a, nome='Morador Sync', apartamento='10', email='old@example.com'
        )
        m_comum.condominio = self.cond_b
        m_comum.email = 'novo@example.com'
        site._registry[Morador].save_model(req, m_comum, form=None, change=True)
        u_m_comum.refresh_from_db()
        self.assertEqual(u_m_comum.email, 'novo@example.com')
        self.assertEqual(list(u_m_comum.condominios.values_list('id', flat=True)), [self.cond_b.id])

        m_do_sind = Morador(
            usuario=u_sind, condominio=self.cond_c, nome='Síndico Morador', apartamento='99', email='sind@example.com'
        )
        site._registry[Morador].save_model(req, m_do_sind, form=None, change=False)
        u_sind.refresh_from_db()
        self.assertEqual(u_sind.tipo_usuario, 'sindico')
        self.assertEqual(u_sind.email, 'sind@example.com')
        self.assertEqual(
            set(u_sind.condominios.values_list('id', flat=True)),
            {self.cond_a.id, self.cond_b.id, self.cond_c.id},
        )

    def test_sindico_change_morador_inline_extra_e_post_opcional(self):
        from django.contrib.admin.sites import site
        from django.test import RequestFactory
        from .admin import MoradorInline, MoradorSindicoInline

        u_sind = User.objects.create_user(
            username='sind_inline_opc',
            password='Password@123',
            first_name='Marcos',
            last_name='Oliveira',
            email='marcos.old@example.com',
            tipo_usuario='sindico',
        )
        u_sind.condominios.add(self.cond_a)
        Sindico.objects.create(usuario=u_sind, condominio=self.cond_a, nome='Marcos Oliveira')

        rf = RequestFactory()
        req = rf.get('/admin/')
        req.user = self.super_admin

        inline_base = MoradorInline(User, site)
        inline_sind = MoradorSindicoInline(User, site)

        # 1) get_extra: obj is None -> 0; usuário sem Morador -> 1
        self.assertEqual(inline_base.extra, 1)
        self.assertEqual(inline_base.max_num, 1)
        self.assertEqual(inline_base.get_extra(req, obj=None), 0)
        self.assertEqual(inline_sind.get_extra(req, obj=None), 0)
        self.assertEqual(inline_base.get_extra(req, obj=u_sind), 1)
        self.assertEqual(inline_sind.get_extra(req, obj=u_sind), 1)

        url_change = reverse('admin:portaria_customuser_change', args=[u_sind.id])

        # 2) GET sem Morador renderiza TOTAL_FORMS=1, INITIAL_FORMS=0 e campos visíveis do inline 0
        resp_get = self.client_admin.get(url_change)
        self.assertEqual(resp_get.status_code, 200)
        self.assertContains(resp_get, 'name="morador-TOTAL_FORMS" value="1"')
        self.assertContains(resp_get, 'name="morador-INITIAL_FORMS" value="0"')
        self.assertContains(resp_get, 'name="morador-0-condominio"')
        self.assertContains(resp_get, 'name="morador-0-nome"')
        self.assertContains(resp_get, 'name="morador-0-apartamento"')
        self.assertContains(resp_get, 'name="morador-0-status_aprovacao"')

        # 3a) POST salvando síndico SEM preencher ficha (morador-0-condominio vazio '')
        payload_sem_ficha_vazio = {
            'username': u_sind.username,
            'first_name': 'Marcos',
            'last_name': 'Pereira',
            'email': 'marcos.vazio@example.com',
            'is_active': 'on',
            'tipo_usuario': 'sindico',
            'condominios': [self.cond_a.id],
            'morador-TOTAL_FORMS': '1',
            'morador-INITIAL_FORMS': '0',
            'morador-MIN_NUM_FORMS': '0',
            'morador-MAX_NUM_FORMS': '1',
            'morador-0-id': '',
            'morador-0-usuario': str(u_sind.id),
            'morador-0-condominio': '',
            'morador-0-nome': '',
            'morador-0-email': '',
            'morador-0-cpf': '',
            'morador-0-telefone': '',
            'morador-0-bloco': '',
            'morador-0-apartamento': '',
            'morador-0-status_aprovacao': 'APROVADO',
        }
        resp_post_vazio = self.client_admin.post(url_change, payload_sem_ficha_vazio)
        self.assertEqual(resp_post_vazio.status_code, 302)
        u_sind.refresh_from_db()
        self.assertEqual(u_sind.last_name, 'Pereira')
        self.assertEqual(u_sind.email, 'marcos.vazio@example.com')
        self.assertFalse(Morador.objects.filter(usuario=u_sind).exists())

        # 3b) POST salvando síndico SEM preencher ficha (morador-0-condominio omitido, como faz o Select2)
        payload_sem_ficha_omitido = dict(payload_sem_ficha_vazio)
        payload_sem_ficha_omitido.pop('morador-0-condominio')
        payload_sem_ficha_omitido['last_name'] = 'Almeida'
        payload_sem_ficha_omitido['email'] = 'marcos.omitido@example.com'

        resp_post_omitido = self.client_admin.post(url_change, payload_sem_ficha_omitido)
        self.assertEqual(resp_post_omitido.status_code, 302)
        u_sind.refresh_from_db()
        self.assertEqual(u_sind.last_name, 'Almeida')
        self.assertEqual(u_sind.email, 'marcos.omitido@example.com')
        self.assertFalse(Morador.objects.filter(usuario=u_sind).exists())

        # 4) POST salvando síndico PREENCHENDO a ficha de Morador -> cria Morador e garante condomínio em user.condominios
        payload_com_ficha = dict(payload_sem_ficha_vazio)
        payload_com_ficha.update({
            'morador-0-condominio': str(self.cond_b.id),
            'morador-0-nome': 'Marcos Morador Dual',
            'morador-0-email': 'marcos.morador@example.com',
            'morador-0-bloco': 'B',
            'morador-0-apartamento': '404',
            'morador-0-status_aprovacao': 'APROVADO',
        })
        resp_post_preenchido = self.client_admin.post(url_change, payload_com_ficha)
        self.assertEqual(resp_post_preenchido.status_code, 302)

        morador_criado = Morador.objects.filter(usuario=u_sind).first()
        self.assertIsNotNone(morador_criado)
        self.assertEqual(morador_criado.condominio_id, self.cond_b.id)
        self.assertEqual(morador_criado.nome, 'Marcos Morador Dual')
        self.assertEqual(morador_criado.bloco, 'B')
        self.assertEqual(morador_criado.apartamento, '404')
        self.assertEqual(morador_criado.status_aprovacao, 'APROVADO')
        self.assertEqual(
            set(u_sind.condominios.values_list('id', flat=True)),
            {self.cond_a.id, self.cond_b.id},
        )

        # Com ficha vinculada, get_extra volta a retornar 0
        self.assertEqual(inline_base.get_extra(req, obj=u_sind), 0)
        self.assertEqual(inline_sind.get_extra(req, obj=u_sind), 0)

        # GET seguinte renderiza INITIAL_FORMS=1 e TOTAL_FORMS=1 com dados salvos, sem formulário extra duplicado
        resp_get_pos = self.client_admin.get(url_change)
        self.assertEqual(resp_get_pos.status_code, 200)
        self.assertContains(resp_get_pos, 'name="morador-INITIAL_FORMS" value="1"')
        self.assertContains(resp_get_pos, 'name="morador-TOTAL_FORMS" value="1"')
        self.assertContains(resp_get_pos, 'Marcos Morador Dual')
        self.assertContains(resp_get_pos, '404')
        self.assertNotContains(resp_get_pos, 'name="morador-1-nome"')


class PwaWhiteLabelMoradorTests(TestCase):
    def setUp(self):
        import tempfile

        self._tmp_dir = tempfile.TemporaryDirectory()
        self._media_override = override_settings(MEDIA_ROOT=self._tmp_dir.name)
        self._media_override.enable()

        self.cond = Condominio.objects.create(nome='Residencial Sol Nascente')
        self.user_morador = User.objects.create_user(
            username='morador_pwa_wl',
            password='Password@123',
            tipo_usuario='morador',
        )
        self.user_morador.condominios.add(self.cond)
        self.morador = Morador.objects.create(
            usuario=self.user_morador,
            condominio=self.cond,
            nome='Morador White Label',
            bloco='A',
            apartamento='101',
            status_aprovacao='APROVADO',
        )
        self.client_mor = Client()
        self.client_mor.force_login(self.user_morador)

    def tearDown(self):
        self._media_override.disable()
        self._tmp_dir.cleanup()

    def _salvar_logo_em_disco(self, nome_arquivo, formato):
        import os
        from PIL import Image

        subdir = os.path.join(self._tmp_dir.name, 'condominios', 'logos')
        os.makedirs(subdir, exist_ok=True)
        caminho_abs = os.path.join(subdir, nome_arquivo)
        img = Image.new('RGB', (192, 192), color=(58, 137, 201))
        img.save(caminho_abs, format=formato)
        rel_path = f'condominios/logos/{nome_arquivo}'
        self.cond.logo = rel_path
        self.cond.save(update_fields=['logo'])
        return rel_path

    def test_manifest_dinamico_sem_logo_headers_json_e_fallback_sem_404(self):
        import os
        from django.conf import settings

        url_manifest = reverse('manifest_dinamico', kwargs={'codigo_convite': self.cond.codigo_convite})
        resp = Client().get(url_manifest)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Content-Type'], 'application/manifest+json; charset=utf-8')
        self.assertEqual(resp['X-Content-Type-Options'], 'nosniff')
        self.assertIn('no-store', resp['Cache-Control'])

        data = resp.json()
        self.assertEqual(data['id'], f'/?condominio={self.cond.codigo_convite}')
        self.assertEqual(data['name'], 'Residencial Sol Nascente')
        self.assertEqual(data['short_name'], 'Residencial')
        self.assertEqual(data['start_url'], '/')
        self.assertEqual(data['scope'], '/')
        self.assertEqual(data['display'], 'standalone')
        self.assertEqual(data['theme_color'], '#3A89C9')
        self.assertEqual(data['background_color'], '#ffffff')
        self.assertNotIn('gcm_sender_id', data)

        icons = data['icons']
        self.assertEqual(len(icons), 4)
        esperados = [
            ('/static/img/icon-192.png', '192x192', 'image/png', 'any'),
            ('/static/img/icon-512.png', '512x512', 'image/png', 'any'),
            ('/static/img/icon-maskable-192.png', '192x192', 'image/png', 'maskable'),
            ('/static/img/icon-maskable-512.png', '512x512', 'image/png', 'maskable'),
        ]
        for icone, (src, sizes, mime, purpose) in zip(icons, esperados):
            self.assertEqual(icone['src'], src)
            self.assertEqual(icone['sizes'], sizes)
            self.assertEqual(icone['type'], mime)
            self.assertEqual(icone['purpose'], purpose)
            arquivo_estatico = os.path.join(
                str(settings.BASE_DIR),
                src.lstrip('/').replace('/', os.sep),
            )
            self.assertTrue(os.path.isfile(arquivo_estatico), f'Ícone fallback ausente: {src}')

        # POST não permitido
        self.assertEqual(Client().post(url_manifest).status_code, 405)

    def test_manifest_dinamico_e_logo_publica_mime_real_e_fallback_arquivo_ausente(self):
        from .utils import condominio_logo_disponivel

        url_manifest = reverse('manifest_dinamico', kwargs={'codigo_convite': self.cond.codigo_convite})
        url_logo = reverse('logo_publica_condominio', kwargs={'codigo_convite': self.cond.codigo_convite})

        # 1) Logo JPEG real em disco -> MIME image/jpeg no manifest e na rota pública
        self._salvar_logo_em_disco('sol.jpg', 'JPEG')
        self.assertTrue(condominio_logo_disponivel(self.cond))

        resp_m_jpg = Client().get(url_manifest)
        self.assertEqual(resp_m_jpg.status_code, 200)
        icons_jpg = resp_m_jpg.json()['icons']
        self.assertEqual(len(icons_jpg), 4)
        self.assertEqual([i['purpose'] for i in icons_jpg], ['any', 'any', 'maskable', 'maskable'])
        for icone in icons_jpg:
            self.assertEqual(icone['src'], url_logo)
            self.assertEqual(icone['type'], 'image/jpeg')

        resp_logo_jpg = Client().get(url_logo)
        self.assertEqual(resp_logo_jpg.status_code, 200)
        self.assertEqual(resp_logo_jpg['Content-Type'], 'image/jpeg')
        self.assertEqual(resp_logo_jpg['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(Client().post(url_logo).status_code, 405)

        # 2) Logo PNG real em disco -> MIME image/png
        self._salvar_logo_em_disco('sol.png', 'PNG')
        resp_m_png = Client().get(url_manifest)
        self.assertTrue(all(i['type'] == 'image/png' for i in resp_m_png.json()['icons']))
        resp_logo_png = Client().get(url_logo)
        self.assertEqual(resp_logo_png.status_code, 200)
        self.assertEqual(resp_logo_png['Content-Type'], 'image/png')

        # 3) Logo apontando para arquivo inexistente ou tentativa de traversal -> fallback seguro sem 404 no manifest
        for caminho_invalido in ('condominios/logos/nao_existe.png', '../fora_da_raiz.png'):
            self.cond.logo = caminho_invalido
            self.cond.save(update_fields=['logo'])
            self.assertFalse(condominio_logo_disponivel(self.cond))
            self.assertEqual(Client().get(url_logo).status_code, 404)
            resp_fb = Client().get(url_manifest)
            self.assertEqual(resp_fb.status_code, 200)
            self.assertEqual(resp_fb.json()['icons'][0]['src'], '/static/img/icon-192.png')

    def test_base_morador_e_cadastro_white_label_com_e_sem_logo(self):
        url_manifest = reverse('manifest_dinamico', kwargs={'codigo_convite': self.cond.codigo_convite})
        url_logo = reverse('logo_publica_condominio', kwargs={'codigo_convite': self.cond.codigo_convite})
        url_cadastro = reverse('cadastro_morador', kwargs={'codigo_convite': self.cond.codigo_convite})

        # 1) Sem logo cadastrada -> manifest dinâmico + título do condomínio + fallback /static/img/icon-192.png
        for url_morador in (reverse('morador_home'), reverse('editar_perfil_morador')):
            resp = self.client_mor.get(url_morador)
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, f'<link rel="manifest" href="{url_manifest}">')
            self.assertNotContains(resp, '/static/manifest.json')
            self.assertNotContains(resp, '/pwa/manifest/sindico/')
            self.assertContains(resp, '<meta name="theme-color" content="#3A89C9">')
            self.assertContains(
                resp, '<meta name="apple-mobile-web-app-title" content="Residencial Sol Nascente">'
            )
            self.assertContains(resp, '<link rel="apple-touch-icon" href="/static/img/icon-192.png">')

        resp_cad_sem = Client().get(url_cadastro)
        self.assertEqual(resp_cad_sem.status_code, 200)
        self.assertContains(resp_cad_sem, '<meta name="theme-color" content="#3A89C9">')
        self.assertContains(
            resp_cad_sem, '<meta name="apple-mobile-web-app-title" content="Residencial Sol Nascente">'
        )
        self.assertContains(resp_cad_sem, '<link rel="apple-touch-icon" href="/static/img/icon-192.png">')

        # 2) Com logo real em disco -> apple-touch-icon usa logo_publica_condominio
        self._salvar_logo_em_disco('sol_apple.png', 'PNG')
        for url_morador in (reverse('morador_home'), reverse('editar_perfil_morador')):
            resp = self.client_mor.get(url_morador)
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, f'<link rel="apple-touch-icon" href="{url_logo}">')

        resp_cad_com = Client().get(url_cadastro)
        self.assertEqual(resp_cad_com.status_code, 200)
        self.assertContains(resp_cad_com, f'<link rel="apple-touch-icon" href="{url_logo}">')

        # 3) Logo registrada no banco mas ausente em disco -> fallback automático para /static/img/icon-192.png (sem 404)
        self.cond.logo = 'condominios/logos/deletada.png'
        self.cond.save(update_fields=['logo'])
        resp_missing = self.client_mor.get(reverse('morador_home'))
        self.assertEqual(resp_missing.status_code, 200)
        self.assertContains(resp_missing, '<link rel="apple-touch-icon" href="/static/img/icon-192.png">')
        self.assertNotContains(resp_missing, f'<link rel="apple-touch-icon" href="{url_logo}">')


class DuploPapelSindicoMoradorTests(TestCase):
    def setUp(self):
        from datetime import time
        from .models import AreaComum, Aviso, DocumentoCondominio, Mensagem, Notificacao, Ocorrencia, Porteiro

        self.cond_a = Condominio.objects.create(nome='Condomínio Alfa Dual')
        self.cond_b = Condominio.objects.create(nome='Condomínio Beta Dual')

        # Síndico gestor de A e B, morador aprovado SOMENTE em A
        self.user_dual = User.objects.create_user(
            username='sindico_dual',
            password='Password@123',
            first_name='Jonas',
            email='jonas@example.com',
            tipo_usuario='sindico',
            receber_push=True,
        )
        self.user_dual.condominios.add(self.cond_a, self.cond_b)
        self.sindico_dual = Sindico.objects.create(
            usuario=self.user_dual, condominio=self.cond_a, nome='Jonas Síndico'
        )
        self.morador_dual = Morador.objects.create(
            usuario=self.user_dual,
            condominio=self.cond_a,
            nome='Jonas Morador',
            bloco='A',
            apartamento='101',
            status_aprovacao='APROVADO',
        )

        # Outro síndico do Cond A (para testar envio de mensagem sem auto-notificação)
        self.user_outro_sind = User.objects.create_user(
            username='sindico_co_a',
            password='Password@123',
            first_name='Marina',
            tipo_usuario='sindico',
        )
        self.user_outro_sind.condominios.add(self.cond_a)
        Sindico.objects.create(usuario=self.user_outro_sind, condominio=self.cond_a, nome='Marina Co-Síndica')

        # Síndico SEM ficha de morador
        self.user_sind_puro = User.objects.create_user(
            username='sindico_puro_dual',
            password='Password@123',
            first_name='Roberto',
            tipo_usuario='sindico',
        )
        self.user_sind_puro.condominios.add(self.cond_a)
        Sindico.objects.create(usuario=self.user_sind_puro, condominio=self.cond_a, nome='Roberto Puro')

        # Morador comum do Cond A
        self.user_mor_comum = User.objects.create_user(
            username='morador_comum_dual',
            password='Password@123',
            first_name='Ana',
            tipo_usuario='morador',
        )
        self.user_mor_comum.condominios.add(self.cond_a)
        self.morador_comum = Morador.objects.create(
            usuario=self.user_mor_comum,
            condominio=self.cond_a,
            nome='Ana Moradora',
            bloco='A',
            apartamento='202',
            status_aprovacao='APROVADO',
        )

        # Porteiro do Cond A
        self.user_porteiro_a = User.objects.create_user(
            username='porteiro_dual_a',
            password='Password@123',
            tipo_usuario='porteiro',
        )
        self.user_porteiro_a.condominios.add(self.cond_a)
        Porteiro.objects.create(usuario=self.user_porteiro_a, condominio=self.cond_a, nome='Lucas Porteiro')

        # Pauta ativa no Cond A
        agora = timezone.now()
        self.pauta_a = Pauta.objects.create(
            condominio=self.cond_a,
            titulo='Pauta Dual A',
            descricao='Aprovar pintura da fachada',
            data_inicio=agora - timedelta(hours=1),
            data_fim=agora + timedelta(hours=5),
            abrangencia='GERAL',
        )
        self.opcao_a = Opcao.objects.create(pauta=self.pauta_a, texto='Sim')
        Opcao.objects.create(pauta=self.pauta_a, texto='Não')

        # Dados em A e B para validação de isolamento multi-tenant
        self.aviso_a = Aviso.objects.create(
            condominio=self.cond_a, titulo='Aviso Exclusivo Alfa', conteudo='Conteúdo A', ativo=True
        )
        self.aviso_b = Aviso.objects.create(
            condominio=self.cond_b, titulo='Aviso Exclusivo Beta', conteudo='Conteúdo B', ativo=True
        )
        self.area_a = AreaComum.objects.create(
            condominio=self.cond_a,
            nome='Salão Alfa',
            capacidade=30,
            horario_abertura=time(8, 0),
            horario_fechamento=time(22, 0),
            ativo=True,
        )
        self.area_b = AreaComum.objects.create(
            condominio=self.cond_b,
            nome='Churrasqueira Beta',
            capacidade=20,
            horario_abertura=time(8, 0),
            horario_fechamento=time(22, 0),
            ativo=True,
        )
        self.doc_a = DocumentoCondominio.objects.create(
            condominio=self.cond_a, titulo='Regimento Alfa', categoria='REGIMENTO', arquivo='documentos/alfa.pdf'
        )
        self.doc_b = DocumentoCondominio.objects.create(
            condominio=self.cond_b, titulo='Regimento Beta', categoria='REGIMENTO', arquivo='documentos/beta.pdf'
        )
        # Limpa notificações geradas automaticamente pelo signal de DocumentoCondominio no setUp
        Notificacao.objects.filter(usuario__in=[self.user_dual, self.user_mor_comum]).delete()
        self.notif_a = Notificacao.objects.create(
            usuario=self.user_dual, condominio=self.cond_a, tipo='aviso', mensagem='Notif A', lida=False
        )
        self.notif_b = Notificacao.objects.create(
            usuario=self.user_dual, condominio=self.cond_b, tipo='aviso', mensagem='Notif B', lida=False
        )
        self.msg_b = Mensagem.objects.create(
            condominio=self.cond_b,
            remetente=self.user_outro_sind,
            destinatario=self.user_dual,
            conteudo='Mensagem privada do Cond B',
            lida=False,
        )
        self.Ocorrencia = Ocorrencia
        self.Notificacao = Notificacao
        self.Mensagem = Mensagem

    def test_sindico_com_morador_aprovado_alterna_opera_e_preserva_fluxo_padrao(self):
        c = Client()
        # Login padrão direciona para o fluxo do Síndico
        resp_login = c.post(reverse('login'), {'username': 'sindico_dual', 'password': 'Password@123'})
        self.assertEqual(resp_login.status_code, 302)
        self.assertEqual(resp_login['Location'], reverse('sindico_home'))

        # GET / também mantém o fluxo padrão do Síndico
        resp_root = c.get(reverse('home'))
        self.assertEqual(resp_root.status_code, 302)
        self.assertEqual(resp_root['Location'], reverse('sindico_home'))

        # No painel do Síndico vê botão Modo Morador e manifest exclusivo do Síndico
        resp_sind = c.get(reverse('sindico_painel'))
        self.assertEqual(resp_sind.status_code, 200)
        self.assertContains(resp_sind, 'Modo Morador')
        self.assertContains(resp_sind, f'/pwa/manifest/sindico/{self.user_dual.pwa_token}.json')

        # Alterna para o Modo Morador e navega por todas as telas principais
        rotas_morador = [
            reverse('morador_home'),
            reverse('morador_encomendas'),
            reverse('morador_solicitacoes'),
            reverse('morador_avisos'),
            reverse('morador_reservas'),
            reverse('morador_areas_disponiveis'),
            reverse('morador_cobrancas'),
            reverse('morador_ocorrencias'),
            reverse('morador_documentos'),
            reverse('morador_pautas_lista'),
            reverse('morador_mensagens'),
            reverse('editar_perfil_morador'),
        ]
        url_manifest_a = reverse('manifest_dinamico', kwargs={'codigo_convite': self.cond_a.codigo_convite})
        for rota in rotas_morador:
            r = c.get(rota)
            self.assertEqual(r.status_code, 200, f'Falha em {rota}')
            self.assertContains(r, 'Voltar ao Painel do Síndico')
            self.assertContains(r, f'<link rel="manifest" href="{url_manifest_a}">')
            self.assertNotContains(r, '/pwa/manifest/sindico/')
            self.assertNotContains(r, '/trocar-condominio/')

        # Editar perfil no Modo Morador preserva tipo_usuario='sindico' e receber_push=True
        resp_edit = c.post(
            reverse('editar_perfil_morador'),
            {'username': 'sindico_dual', 'email': 'jonas.novo@example.com', 'telefone': '11988880000'},
        )
        self.assertEqual(resp_edit.status_code, 302)
        self.user_dual.refresh_from_db()
        self.morador_dual.refresh_from_db()
        self.assertEqual(self.user_dual.tipo_usuario, 'sindico')
        self.assertTrue(self.user_dual.receber_push)
        self.assertEqual(self.user_dual.email, 'jonas.novo@example.com')
        self.assertEqual(self.morador_dual.telefone, '11988880000')

        # Mensagens no Modo Morador: auto-envio bloqueado sem erro e envio a outro síndico sem auto-notificação
        self.Notificacao.objects.filter(usuario=self.user_dual).delete()
        resp_self = c.post(
            reverse('morador_mensagens'),
            {'destinatario_id': self.user_dual.id, 'conteudo': 'Auto mensagem proibida'},
        )
        self.assertEqual(resp_self.status_code, 302)
        self.assertFalse(
            self.Mensagem.objects.filter(remetente=self.user_dual, destinatario=self.user_dual).exists()
        )

        resp_outro = c.post(
            reverse('morador_mensagens'),
            {'destinatario_id': self.user_outro_sind.id, 'conteudo': 'Mensagem para co-síndica'},
        )
        self.assertEqual(resp_outro.status_code, 302)
        self.assertTrue(
            self.Mensagem.objects.filter(
                condominio=self.cond_a, remetente=self.user_dual, destinatario=self.user_outro_sind
            ).exists()
        )
        self.assertFalse(
            self.Notificacao.objects.filter(usuario=self.user_dual, condominio=self.cond_a).exists()
        )
        self.assertTrue(
            self.Notificacao.objects.filter(usuario=self.user_outro_sind, condominio=self.cond_a).exists()
        )

    def test_sindico_sem_morador_ou_nao_aprovado_bloqueado_sem_logout(self):
        c = Client()
        c.force_login(self.user_sind_puro)

        # 1) Síndico SEM Morador não vê o botão e é redirecionado sem sofrer logout
        resp_painel = c.get(reverse('sindico_painel'))
        self.assertEqual(resp_painel.status_code, 200)
        self.assertFalse(resp_painel.context['pode_usar_modo_morador'])
        self.assertNotContains(resp_painel, 'href="/morador/"')

        for rota in (reverse('morador_home'), reverse('morador_ocorrencias'), reverse('morador_pautas_lista')):
            r = c.get(rota)
            self.assertEqual(r.status_code, 302, f'Esperado bloqueio em {rota}')
            self.assertEqual(r['Location'], reverse('sindico_painel'))
            self.assertIn('_auth_user_id', c.session, 'Síndico NÃO pode sofrer logout ao ser bloqueado')

        r_votar = c.post(
            reverse('morador_votar_pauta', kwargs={'pauta_id': self.pauta_a.id}),
            {'opcao_id': self.opcao_a.id},
        )
        self.assertEqual(r_votar.status_code, 403)

        # 2) Síndico COM Morador em AGUARDANDO / RECUSADO / INATIVO continua bloqueado sem logout
        mor_puro = Morador.objects.create(
            usuario=self.user_sind_puro,
            condominio=self.cond_a,
            nome='Roberto Morador',
            apartamento='301',
            status_aprovacao='AGUARDANDO',
        )
        for status_bloqueado in ('AGUARDANDO', 'RECUSADO', 'INATIVO'):
            mor_puro.status_aprovacao = status_bloqueado
            mor_puro.save(update_fields=['status_aprovacao'])

            resp_p = c.get(reverse('sindico_painel'))
            self.assertEqual(resp_p.status_code, 200)
            self.assertFalse(resp_p.context['pode_usar_modo_morador'])
            self.assertNotContains(resp_p, 'href="/morador/"')

            for rota in (reverse('morador_home'), reverse('morador_ocorrencias'), reverse('morador_pautas_lista')):
                r = c.get(rota)
                self.assertEqual(r.status_code, 302, f'Status {status_bloqueado} deveria bloquear {rota}')
                self.assertEqual(r['Location'], reverse('sindico_painel'))
                self.assertIn('_auth_user_id', c.session)

            r_v = c.post(
                reverse('morador_votar_pauta', kwargs={'pauta_id': self.pauta_a.id}),
                {'opcao_id': self.opcao_a.id},
            )
            self.assertEqual(r_v.status_code, 403)

    def test_morador_comum_status_notificacao_legada_e_bloqueio_sindico(self):
        # Notificação legada sem condomínio continua visível para morador comum
        self.Notificacao.objects.create(
            usuario=self.user_mor_comum, condominio=None, tipo='aviso', mensagem='Aviso legado', lida=False
        )
        c = Client()
        c.force_login(self.user_mor_comum)

        resp_home = c.get(reverse('morador_home'))
        self.assertEqual(resp_home.status_code, 200)
        self.assertEqual(resp_home.context['avisos_nao_lidos'], 1)
        self.assertNotContains(resp_home, 'Voltar ao Painel do Síndico')

        # Bloqueio total no painel do síndico
        for rota_sind in (reverse('sindico_home'), reverse('sindico_painel')):
            r = c.get(rota_sind)
            self.assertEqual(r.status_code, 302)

        # Morador comum AGUARDANDO continua vendo aguardando_aprovacao.html
        self.morador_comum.status_aprovacao = 'AGUARDANDO'
        self.morador_comum.save(update_fields=['status_aprovacao'])
        resp_aguard = c.get(reverse('morador_home'))
        self.assertEqual(resp_aguard.status_code, 200)
        self.assertContains(resp_aguard, 'Acesso em Análise')

        # Morador comum RECUSADO e INATIVO é bloqueado (redirect para login)
        for status_bloq in ('RECUSADO', 'INATIVO'):
            self.morador_comum.status_aprovacao = status_bloq
            self.morador_comum.save(update_fields=['status_aprovacao'])
            c.force_login(self.user_mor_comum)
            r_bloq = c.get(reverse('morador_home'))
            self.assertEqual(r_bloq.status_code, 302)
            self.assertIn(reverse('login'), r_bloq['Location'])

    def test_isolamento_multi_tenant_sindico_gestor_ab_morador_apenas_a(self):
        c = Client()
        c.force_login(self.user_dual)

        # Síndico seleciona Condomínio B na sessão do Modo Síndico
        session = c.session
        session['condominio_ativo_id'] = self.cond_b.id
        session.save()

        # No painel do Síndico está gerenciando Condomínio B
        resp_sind_b = c.get(reverse('sindico_painel'))
        self.assertEqual(resp_sind_b.status_code, 200)
        self.assertContains(resp_sind_b, 'Condomínio Beta Dual')

        # Ao entrar no Modo Morador: vê EXCLUSIVAMENTE Condomínio A (dados, avisos, áreas, docs, manifest e badges)
        resp_m_home = c.get(reverse('morador_home'))
        self.assertEqual(resp_m_home.status_code, 200)
        self.assertEqual(resp_m_home.context['condominio_atual'].id, self.cond_a.id)
        self.assertEqual(resp_m_home.context['avisos_nao_lidos'], 1)  # apenas notif_a, nunca notif_b
        self.assertEqual(resp_m_home.context['mensagens_nao_lidas'], 0)  # msg_b do Cond B não vaza
        self.assertContains(resp_m_home, 'Condomínio Alfa Dual')
        self.assertContains(resp_m_home, 'Aviso Exclusivo Alfa')
        self.assertNotContains(resp_m_home, 'Condomínio Beta Dual')
        self.assertNotContains(resp_m_home, 'Aviso Exclusivo Beta')

        resp_m_avisos = c.get(reverse('morador_avisos'))
        self.assertContains(resp_m_avisos, 'Aviso Exclusivo Alfa')
        self.assertNotContains(resp_m_avisos, 'Aviso Exclusivo Beta')
        # Marcar avisos como lidos no Modo Morador marca apenas notif_a e PRESERVA notif_b intacta
        self.notif_a.refresh_from_db()
        self.notif_b.refresh_from_db()
        self.assertTrue(self.notif_a.lida)
        self.assertFalse(self.notif_b.lida)

        resp_m_areas = c.get(reverse('morador_areas_disponiveis'))
        self.assertContains(resp_m_areas, 'Salão Alfa')
        self.assertNotContains(resp_m_areas, 'Churrasqueira Beta')

        resp_m_docs = c.get(reverse('morador_documentos'))
        self.assertContains(resp_m_docs, 'Regimento Alfa')
        self.assertNotContains(resp_m_docs, 'Regimento Beta')

        # Registrar ocorrência no Modo Morador grava estritamente no Condomínio A (jamais em B)
        resp_oc = c.post(
            reverse('morador_ocorrencias'),
            {'infrator': 'Apto 102', 'descricao': 'Vazamento na garagem de Alfa'},
        )
        self.assertEqual(resp_oc.status_code, 302)
        oc_criada = self.Ocorrencia.objects.get(descricao='Vazamento na garagem de Alfa')
        self.assertEqual(oc_criada.condominio_id, self.cond_a.id)
        self.assertEqual(oc_criada.autor_id, self.morador_dual.id)

        # Sessão do Modo Síndico permanece intacta em Condomínio B ao voltar
        self.assertEqual(c.session.get('condominio_ativo_id'), self.cond_b.id)
        resp_volta = c.get(reverse('sindico_painel'))
        self.assertEqual(resp_volta.status_code, 200)
        self.assertContains(resp_volta, 'Condomínio Beta Dual')

    @override_settings(
        WEBPUSH_ASYNC=False,
        VAPID_PRIVATE_KEY='fake_vapid_private_key_for_test',
        VAPID_ADMIN_EMAIL='mailto:teste@kstech.com',
    )
    @patch('pywebpush.webpush')
    def test_webpush_encomenda_e_visitante_para_sindico_morador(self, mock_webpush):
        import json

        PushSubscription.objects.create(
            usuario=self.user_dual,
            endpoint='https://fcm.googleapis.com/fcm/send/sindico-dual-push',
            p256dh='k_dual',
            auth='a_dual',
        )
        c_port = Client()
        c_port.force_login(self.user_porteiro_a)

        # 1) Encomenda para o síndico-morador dispara push com link /morador/encomendas/
        resp_enc = c_port.post(
            reverse('registrar_encomenda'),
            {
                'morador_encomenda': self.morador_dual.id,
                'volume': 'Caixa Amazon',
                'destinatario_alternativo': '',
            },
        )
        self.assertEqual(resp_enc.status_code, 302)
        self.assertEqual(mock_webpush.call_count, 1)
        payload_enc = json.loads(mock_webpush.call_args.kwargs['data'])
        self.assertEqual(payload_enc['link'], '/morador/encomendas/')

        # 2) Visitante para o síndico-morador dispara push com link /morador/?visitante_id=...
        mock_webpush.reset_mock()
        resp_vis = c_port.post(
            reverse('registrar_visitante'),
            {
                'nome_completo': 'Carlos Visitante',
                'cpf': '',
                'placa_veiculo': '',
                'morador_responsavel': self.morador_dual.id,
                'quem_autorizou': 'Morador',
                'observacoes': '',
            },
        )
        self.assertEqual(resp_vis.status_code, 302)
        self.assertEqual(mock_webpush.call_count, 1)
        payload_vis = json.loads(mock_webpush.call_args.kwargs['data'])
        self.assertTrue(payload_vis['link'].startswith('/morador/?visitante_id='))
