"""
=============================================================================
 SUÍTE DE TESTES DE CONCORRÊNCIA (RACE CONDITIONS)
 Sistema de Gestão Condominial Antigravity
=============================================================================

 COMO EXECUTAR (localhost):
   cd "c:\\Users\\disci\\Desktop\\gestao_condominio - PostgreSQL"
   venv\\Scripts\\python manage.py test portaria.tests_concurrency -v2

 OBJETIVO:
   - Simular dois zeladores aceitando a mesma O.S. no mesmo milissegundo
   - Simular dois síndicos aprovando a mesma reserva simultaneamente
   - Simular dois moradores tentando reservar o mesmo horário
   - Verificar integridade de contadores sob carga concorrente
   - Testar isolamento de transações atômicas

 NOTA TÉCNICA:
   Estes testes usam threading para simular concorrência real dentro do
   processo do Django TestCase. O banco de teste PostgreSQL suporta
   select_for_update() nativamente, diferente do SQLite.
=============================================================================
"""
import threading
import time
from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase, TransactionTestCase
from django.db import connection, transaction
from django.db.models import F
from django.utils import timezone
from django.contrib.auth import get_user_model

from portaria.models import (
    Condominio, Sindico, Morador, Zelador,
    Solicitacao, OrdemServico, Reserva, AreaComum,
    Cobranca, Encomenda, Notificacao
)
from portaria.models_zelador import EstoqueZelador
from portaria.utils import criar_reserva_area_comum

User = get_user_model()


class BaseConcurrencyTestCase(TransactionTestCase):
    """
    TransactionTestCase é necessário para testes de concorrência real,
    pois permite que threads separadas vejam commits intermediários.
    """

    def setUp(self):
        self.cond = Condominio.objects.create(
            nome='Condomínio Concorrência',
            endereco='Rua Race Condition, 42',
            ativo=True
        )

        # Zelador 1
        self.user_zelador_1 = User.objects.create_user(
            username='zelador_race_1', password='Teste@123',
            first_name='Zelador1', tipo_usuario='zelador'
        )
        self.user_zelador_1.condominios.add(self.cond)

        # Zelador 2
        self.user_zelador_2 = User.objects.create_user(
            username='zelador_race_2', password='Teste@456',
            first_name='Zelador2', tipo_usuario='zelador'
        )
        self.user_zelador_2.condominios.add(self.cond)

        # Síndico 1
        self.user_sindico_1 = User.objects.create_user(
            username='sindico_race_1', password='Sindico@1',
            first_name='Sindico1', tipo_usuario='sindico'
        )
        self.user_sindico_1.condominios.add(self.cond)
        self.sindico_1 = Sindico.objects.create(
            usuario=self.user_sindico_1,
            nome='Sindico Concorrência 1',
            condominio=self.cond
        )

        # Síndico 2
        self.user_sindico_2 = User.objects.create_user(
            username='sindico_race_2', password='Sindico@2',
            first_name='Sindico2', tipo_usuario='sindico'
        )
        self.user_sindico_2.condominios.add(self.cond)
        self.sindico_2 = Sindico.objects.create(
            usuario=self.user_sindico_2,
            nome='Sindico Concorrência 2',
            condominio=self.cond
        )

        # Morador 1
        self.user_morador_1 = User.objects.create_user(
            username='morador_race_1', password='Morador@1',
            first_name='Morador1', tipo_usuario='morador'
        )
        self.user_morador_1.condominios.add(self.cond)
        self.morador_1 = Morador.objects.create(
            usuario=self.user_morador_1,
            condominio=self.cond,
            nome='Morador Race 1',
            apartamento='101', bloco='A'
        )

        # Morador 2
        self.user_morador_2 = User.objects.create_user(
            username='morador_race_2', password='Morador@2',
            first_name='Morador2', tipo_usuario='morador'
        )
        self.user_morador_2.condominios.add(self.cond)
        self.morador_2 = Morador.objects.create(
            usuario=self.user_morador_2,
            condominio=self.cond,
            nome='Morador Race 2',
            apartamento='102', bloco='A'
        )


# ═══════════════════════════════════════════════════════════════════════
# 1. RACE CONDITION: DOIS ZELADORES ACEITANDO A MESMA O.S.
# ═══════════════════════════════════════════════════════════════════════

class OrdemServicoRaceConditionTest(BaseConcurrencyTestCase):
    """
    Cenário: Uma O.S. com status 'Pendente' existe.
    Dois zeladores clicam 'Aceitar' (mudar para 'Em Andamento') no mesmo instante.
    Apenas UM deve conseguir. A O.S. não pode ficar em estado inconsistente.
    """

    def test_dois_zeladores_aceitam_mesma_os_simultaneamente(self):
        os_obj = OrdemServico.objects.create(
            condominio=self.cond,
            titulo='Consertar portão',
            descricao='Portão principal travando',
            status='Pendente'
        )
        os_id = os_obj.id

        resultados = {'zelador_1': None, 'zelador_2': None}
        errors = []
        barrier = threading.Barrier(2, timeout=10)

        def aceitar_os(zelador_user, resultado_key):
            try:
                barrier.wait()
                with transaction.atomic():
                    os_locked = OrdemServico.objects.select_for_update().get(id=os_id)
                    if os_locked.status == 'Pendente':
                        os_locked.status = 'Em Andamento'
                        os_locked.zelador = zelador_user
                        os_locked.save()
                        resultados[resultado_key] = 'SUCESSO'
                    else:
                        resultados[resultado_key] = 'JA_ACEITA'
            except Exception as e:
                errors.append(str(e))
                resultados[resultado_key] = f'ERRO: {e}'
            finally:
                connection.close()

        t1 = threading.Thread(target=aceitar_os, args=(self.user_zelador_1, 'zelador_1'))
        t2 = threading.Thread(target=aceitar_os, args=(self.user_zelador_2, 'zelador_2'))

        t1.start()
        t2.start()
        t1.join(timeout=15)
        t2.join(timeout=15)

        os_obj.refresh_from_db()

        # A O.S. deve estar 'Em Andamento'
        self.assertEqual(os_obj.status, 'Em Andamento',
                         msg=f'O.S. em estado inesperado: {os_obj.status}')

        # Exatamente UM zelador deve ter sucesso
        success_count = sum(1 for v in resultados.values() if v == 'SUCESSO')
        self.assertEqual(success_count, 1,
                         msg=f'Esperado 1 sucesso, obteve {success_count}. Resultados: {resultados}')

        # A O.S. deve ter APENAS UM zelador atribuído
        self.assertIsNotNone(os_obj.zelador,
                             msg='O.S. sem zelador atribuído após race condition!')

    def test_conclusao_simultanea_da_mesma_os(self):
        """
        Dois zeladores tentam concluir a mesma O.S. no mesmo instante.
        Apenas um deve conseguir definir a data de conclusão.
        """
        os_obj = OrdemServico.objects.create(
            condominio=self.cond,
            titulo='Trocar lâmpadas',
            descricao='Corredor bloco A',
            status='Em Andamento',
            zelador=self.user_zelador_1
        )
        os_id = os_obj.id

        resultados = {'t1': None, 't2': None}
        barrier = threading.Barrier(2, timeout=10)

        def concluir_os(resultado_key):
            try:
                barrier.wait()
                with transaction.atomic():
                    os_locked = OrdemServico.objects.select_for_update().get(id=os_id)
                    if os_locked.status != 'Concluída':
                        os_locked.status = 'Concluída'
                        os_locked.data_conclusao = timezone.now()
                        os_locked.save()
                        resultados[resultado_key] = 'CONCLUIU'
                    else:
                        resultados[resultado_key] = 'JA_CONCLUIDA'
            except Exception as e:
                resultados[resultado_key] = f'ERRO: {e}'
            finally:
                connection.close()

        t1 = threading.Thread(target=concluir_os, args=('t1',))
        t2 = threading.Thread(target=concluir_os, args=('t2',))

        t1.start()
        t2.start()
        t1.join(timeout=15)
        t2.join(timeout=15)

        os_obj.refresh_from_db()
        self.assertEqual(os_obj.status, 'Concluída')
        self.assertIsNotNone(os_obj.data_conclusao)

        concluiu_count = sum(1 for v in resultados.values() if v == 'CONCLUIU')
        self.assertEqual(concluiu_count, 1,
                         msg=f'Apenas 1 thread deveria concluir. Resultados: {resultados}')


# ═══════════════════════════════════════════════════════════════════════
# 2. RACE CONDITION: RESERVA DUPLICADA NO MESMO HORÁRIO
# ═══════════════════════════════════════════════════════════════════════

class ReservaDuplicadaRaceConditionTest(BaseConcurrencyTestCase):
    """
    Cenário: Dois moradores tentam reservar a mesma área comum
    no mesmo dia/horário simultaneamente.
    """

    def test_dois_moradores_reservam_mesmo_horario(self):
        area = AreaComum.objects.create(
            condominio=self.cond,
            nome='Salão de Festas',
            capacidade=50,
            horario_abertura='08:00',
            horario_fechamento='22:00'
        )
        data_reserva = date.today() + timedelta(days=7)

        resultados = {'morador_1': None, 'morador_2': None}
        barrier = threading.Barrier(2, timeout=10)

        def fazer_reserva(morador, resultado_key):
            try:
                barrier.wait()
                _, criada = criar_reserva_area_comum(
                    area_id=area.id,
                    morador=morador,
                    data=data_reserva,
                    horario_inicio='18:00',
                    horario_fim='22:00',
                )
                resultados[resultado_key] = 'RESERVOU' if criada else 'JA_RESERVADO'
            except Exception as e:
                resultados[resultado_key] = f'ERRO: {e}'
            finally:
                connection.close()

        t1 = threading.Thread(target=fazer_reserva, args=(self.morador_1, 'morador_1'))
        t2 = threading.Thread(target=fazer_reserva, args=(self.morador_2, 'morador_2'))

        t1.start()
        t2.start()
        t1.join(timeout=15)
        t2.join(timeout=15)

        reservas_count = Reserva.objects.filter(
            area=area,
            data=data_reserva,
            horario_inicio='18:00'
        ).count()

        self.assertEqual(reservas_count, 1,
                         msg=f'Esperava 1 reserva, encontrou {reservas_count}. '
                             f'Resultados: {resultados}')
        self.assertEqual(sorted(resultados.values()), ['JA_RESERVADO', 'RESERVOU'])

        # Reservas CANCELADA ou RECUSADA não devem impedir nova reserva na mesma área/data
        Reserva.objects.filter(area=area, data=data_reserva).update(status='CANCELADA')
        nova_reserva, criada_apos_cancelamento = criar_reserva_area_comum(
            area_id=area.id,
            morador=self.morador_2,
            data=data_reserva,
            horario_inicio='18:00',
            horario_fim='22:00',
        )
        self.assertTrue(criada_apos_cancelamento)
        self.assertIsNotNone(nova_reserva)


# ═══════════════════════════════════════════════════════════════════════
# 3. RACE CONDITION: ATUALIZAÇÃO DE ESTOQUE CONCORRENTE
# ═══════════════════════════════════════════════════════════════════════

class EstoqueRaceConditionTest(BaseConcurrencyTestCase):
    """
    Cenário: Dois zeladores decrementam o estoque do mesmo item
    simultaneamente. O resultado final deve ser matematicamente correto.
    """

    def test_decremento_concorrente_de_estoque(self):
        """
        Item com 10 unidades. Dois zeladores retiram 3 cada.
        Resultado esperado: 4 unidades.
        """
        item = EstoqueZelador.objects.create(
            condominio=self.cond,
            nome='Lâmpada LED',
            quantidade_atual=10,
            quantidade_minima=2
        )
        item_id = item.id

        resultados = {'t1': None, 't2': None}
        barrier = threading.Barrier(2, timeout=10)

        def retirar_estoque(quantidade, resultado_key):
            try:
                barrier.wait()
                with transaction.atomic():
                    item_locked = EstoqueZelador.objects.select_for_update().get(id=item_id)
                    if item_locked.quantidade_atual >= quantidade:
                        item_locked.quantidade_atual -= quantidade
                        item_locked.save()
                        resultados[resultado_key] = f'RETIROU_{quantidade}'
                    else:
                        resultados[resultado_key] = 'SEM_ESTOQUE'
            except Exception as e:
                resultados[resultado_key] = f'ERRO: {e}'
            finally:
                connection.close()

        t1 = threading.Thread(target=retirar_estoque, args=(3, 't1'))
        t2 = threading.Thread(target=retirar_estoque, args=(3, 't2'))

        t1.start()
        t2.start()
        t1.join(timeout=15)
        t2.join(timeout=15)

        item.refresh_from_db()
        self.assertEqual(item.quantidade_atual, 4,
                         msg=f'Estoque deveria ser 4, mas é {item.quantidade_atual}. '
                             f'Resultados: {resultados}')

    def test_estoque_nao_fica_negativo(self):
        """
        Item com 2 unidades. Dois zeladores tentam retirar 2 cada.
        Apenas um deve conseguir. O estoque não pode ficar negativo.
        """
        item = EstoqueZelador.objects.create(
            condominio=self.cond,
            nome='Saco de Lixo 100L',
            quantidade_atual=2,
            quantidade_minima=1
        )
        item_id = item.id

        resultados = {'t1': None, 't2': None}
        barrier = threading.Barrier(2, timeout=10)

        def retirar_tudo(resultado_key):
            try:
                barrier.wait()
                with transaction.atomic():
                    item_locked = EstoqueZelador.objects.select_for_update().get(id=item_id)
                    if item_locked.quantidade_atual >= 2:
                        item_locked.quantidade_atual -= 2
                        item_locked.save()
                        resultados[resultado_key] = 'RETIROU'
                    else:
                        resultados[resultado_key] = 'SEM_ESTOQUE'
            except Exception as e:
                resultados[resultado_key] = f'ERRO: {e}'
            finally:
                connection.close()

        t1 = threading.Thread(target=retirar_tudo, args=('t1',))
        t2 = threading.Thread(target=retirar_tudo, args=('t2',))

        t1.start()
        t2.start()
        t1.join(timeout=15)
        t2.join(timeout=15)

        item.refresh_from_db()
        self.assertGreaterEqual(item.quantidade_atual, 0,
                                msg=f'ESTOQUE NEGATIVO: {item.quantidade_atual}')

        retirou_count = sum(1 for v in resultados.values() if v == 'RETIROU')
        self.assertEqual(retirou_count, 1,
                         msg=f'Apenas 1 deveria retirar. Resultados: {resultados}')


# ═══════════════════════════════════════════════════════════════════════
# 4. RACE CONDITION: APROVAÇÃO DUPLA DE RESERVA POR SÍNDICOS
# ═══════════════════════════════════════════════════════════════════════

class AprovacaoReservaRaceConditionTest(BaseConcurrencyTestCase):
    """
    Cenário: Uma reserva está 'PENDENTE'.
    Dois síndicos clicam 'Aprovar' ao mesmo tempo.
    Não devemos ter duplicidade de aprovações ou notificações.
    """

    def test_dois_sindicos_aprovam_mesma_reserva(self):
        area = AreaComum.objects.create(
            condominio=self.cond,
            nome='Piscina',
            capacidade=30,
            horario_abertura='06:00',
            horario_fechamento='20:00'
        )
        reserva = Reserva.objects.create(
            area=area,
            morador=self.morador_1,
            data=date.today() + timedelta(days=3),
            horario_inicio='10:00',
            horario_fim='14:00',
            status='PENDENTE'
        )
        reserva_id = reserva.id

        resultados = {'sindico_1': None, 'sindico_2': None}
        barrier = threading.Barrier(2, timeout=10)

        def aprovar_reserva(resultado_key):
            try:
                barrier.wait()
                with transaction.atomic():
                    res_locked = Reserva.objects.select_for_update().get(id=reserva_id)
                    if res_locked.status == 'PENDENTE':
                        res_locked.status = 'APROVADA'
                        res_locked.save()
                        resultados[resultado_key] = 'APROVOU'
                    else:
                        resultados[resultado_key] = 'JA_APROVADA'
            except Exception as e:
                resultados[resultado_key] = f'ERRO: {e}'
            finally:
                connection.close()

        t1 = threading.Thread(target=aprovar_reserva, args=('sindico_1',))
        t2 = threading.Thread(target=aprovar_reserva, args=('sindico_2',))

        t1.start()
        t2.start()
        t1.join(timeout=15)
        t2.join(timeout=15)

        reserva.refresh_from_db()
        self.assertEqual(reserva.status, 'APROVADA')

        aprovacoes = sum(1 for v in resultados.values() if v == 'APROVOU')
        self.assertEqual(aprovacoes, 1,
                         msg=f'Apenas 1 síndico deveria aprovar. Resultados: {resultados}')


# ═══════════════════════════════════════════════════════════════════════
# 5. TESTE DE INTEGRIDADE: CRIAÇÃO MASSIVA CONCORRENTE
# ═══════════════════════════════════════════════════════════════════════

class CriacaoMassivaConcorrenteTest(BaseConcurrencyTestCase):
    """
    Simula 10 threads criando solicitações simultaneamente.
    O total final deve ser exatamente 10.
    """

    def test_criacao_concorrente_de_solicitacoes(self):
        NUM_THREADS = 10
        resultados = {}
        barrier = threading.Barrier(NUM_THREADS, timeout=30)

        def criar_solicitacao(index):
            try:
                barrier.wait()
                with transaction.atomic():
                    Solicitacao.objects.create(
                        tipo='MANUTENCAO',
                        descricao=f'Solicitação concorrente #{index}',
                        condominio=self.cond,
                        morador=self.morador_1,
                        status='PENDENTE',
                        criado_por=self.user_morador_1
                    )
                    resultados[index] = 'CRIOU'
            except Exception as e:
                resultados[index] = f'ERRO: {e}'
            finally:
                connection.close()

        threads = []
        for i in range(NUM_THREADS):
            t = threading.Thread(target=criar_solicitacao, args=(i,))
            threads.append(t)
            t.start()

        for t in threads:
            t.join(timeout=30)

        total = Solicitacao.objects.filter(
            condominio=self.cond,
            descricao__startswith='Solicitação concorrente'
        ).count()

        sucesso = sum(1 for v in resultados.values() if v == 'CRIOU')
        self.assertEqual(total, NUM_THREADS,
                         msg=f'Esperava {NUM_THREADS} solicitações, encontrou {total}. '
                             f'Resultados: {resultados}')
        self.assertEqual(sucesso, NUM_THREADS,
                         msg=f'Nem todas as threads criaram com sucesso. '
                             f'Resultados: {resultados}')
