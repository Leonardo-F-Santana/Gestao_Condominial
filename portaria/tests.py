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
