from django.db import models

from django.contrib.auth.models import AbstractUser

from django.conf import settings

from django.utils import timezone

from django.core.validators import MinValueValidator

from django.db.models.signals import post_delete, post_save

from django.dispatch import receiver

import uuid

from .pwa_sindico import (
    construir_branding_pwa_sindico,
    gerar_icones_pwa_sindico,
    remover_arquivo_storage_seguro,
    remover_arquivos_pwa_sindico,
    upload_pwa_logo_sindico,
    validar_logo_pwa_sindico,
)

class Condominio(models.Model):

    pass

    nome = models.CharField(max_length=100, verbose_name="Nome do Condomínio")

    endereco = models.CharField(max_length=200, blank=True, verbose_name="Endereço")

    cnpj = models.CharField(max_length=18, blank=True, verbose_name="CNPJ")

    telefone = models.CharField(max_length=20, blank=True, verbose_name="Telefone")

    email = models.EmailField(blank=True, verbose_name="E-mail")

    logo = models.ImageField(upload_to='condominios/', blank=True, verbose_name="Logo")

    codigo_convite = models.UUIDField(default=uuid.uuid4, unique=True, verbose_name="Código de Convite")

    data_criacao = models.DateTimeField(auto_now_add=True, verbose_name="Data de Cadastro")

    ativo = models.BooleanField(default=True, verbose_name="Ativo")

    def __str__(self):

        return self.nome

    class Meta:

        verbose_name = "Condomínio"

        verbose_name_plural = "Condomínios"

        ordering = ['nome']

class CustomUser(AbstractUser):

    TIPO_CHOICES = (
        ('sindico', 'Síndico'),
        ('porteiro', 'Porteiro'),
        ('morador', 'Morador'),
        ('zelador', 'Zelador'),
        ('admin', 'Administrador SaaS'),
    )
    tipo_usuario = models.CharField(max_length=20, choices=TIPO_CHOICES, default='morador', verbose_name="Tipo de Usuário")

    condominios = models.ManyToManyField(Condominio, blank=True, related_name='usuarios')

    receber_push = models.BooleanField(default=False, verbose_name="Permitir Push")

    pwa_nome = models.CharField(
        max_length=40,
        blank=True,
        null=True,
        verbose_name="Nome personalizado do PWA",
        help_text="Opcional. Recomendado até 15 caracteres — ex.: Síndico Jonas",
    )

    pwa_logo = models.ImageField(
        upload_to=upload_pwa_logo_sindico,
        blank=True,
        null=True,
        validators=[validar_logo_pwa_sindico],
        verbose_name="Logotipo personalizado do PWA",
        help_text="Opcional. PNG, JPG ou WebP (máx. 2 MB). Gera ícones 180x180, 192x192 e 512x512 automaticamente.",
    )

    pwa_token = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False,
        verbose_name="Token PWA",
    )

    pwa_updated_at = models.DateTimeField(
        default=timezone.now,
        editable=False,
        verbose_name="Última atualização do PWA",
    )

    def save(self, *args, **kwargs):
        if self.tipo_usuario == 'admin':
            self.is_staff = True
            self.is_superuser = True

        update_fields = kwargs.get('update_fields')
        if update_fields is not None:
            update_fields_set = set(update_fields)
            if 'pwa_nome' not in update_fields_set and 'pwa_logo' not in update_fields_set:
                super().save(*args, **kwargs)
                return
        else:
            update_fields_set = None

        if isinstance(self.pwa_nome, str):
            self.pwa_nome = self.pwa_nome.strip() or None

        old_pwa_nome = None
        old_pwa_logo_name = None
        is_creating = self.pk is None
        if not is_creating:
            prev = (
                CustomUser.objects.filter(pk=self.pk)
                .values('pwa_nome', 'pwa_logo')
                .first()
            )
            if prev is not None:
                old_pwa_nome = prev['pwa_nome']
                old_pwa_logo_name = prev['pwa_logo'] or None
            else:
                is_creating = True

        logo_field = self.pwa_logo
        has_new_upload = bool(logo_field and not getattr(logo_field, '_committed', True))
        current_logo_name = (logo_field.name or None) if logo_field else None
        logo_cleared = bool(old_pwa_logo_name and not current_logo_name)
        logo_changed = has_new_upload or logo_cleared or (current_logo_name != old_pwa_logo_name)
        nome_changed = (
            (not is_creating and self.pwa_nome != old_pwa_nome)
            or (is_creating and bool(self.pwa_nome))
        )

        if nome_changed or logo_changed:
            self.pwa_updated_at = timezone.now()
            if update_fields_set is not None and 'pwa_updated_at' not in update_fields_set:
                kwargs['update_fields'] = list(update_fields_set | {'pwa_updated_at'})

        storage = self.pwa_logo.storage
        super().save(*args, **kwargs)

        new_logo_name = (self.pwa_logo.name or None) if self.pwa_logo else None

        if logo_cleared:
            remover_arquivos_pwa_sindico(storage, self.pwa_token, old_logo_name=old_pwa_logo_name)
        elif has_new_upload or (logo_changed and new_logo_name):
            gerar_icones_pwa_sindico(self)
            if old_pwa_logo_name and old_pwa_logo_name != new_logo_name:
                remover_arquivo_storage_seguro(storage, old_pwa_logo_name)

    def get_pwa_branding(self):
        return construir_branding_pwa_sindico(self)

    @property

    def get_condominio_ativo(self):

        pass

        return self.condominios.first()

    @property

    def condominio(self):

        pass

        return self.get_condominio_ativo

    def __str__(self):

        condominio_ativo = self.get_condominio_ativo

        if condominio_ativo:

            return f"{self.username} - {condominio_ativo.nome}"

        return self.username


@receiver(post_delete, sender=CustomUser)
def limpar_arquivos_pwa_ao_excluir_usuario(sender, instance, **kwargs):
    logo_name = (instance.pwa_logo.name or None) if instance.pwa_logo else None
    if logo_name or instance.pwa_token:
        remover_arquivos_pwa_sindico(instance.pwa_logo.storage, instance.pwa_token, old_logo_name=logo_name)


class Sindico(models.Model):

    pass

    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='sindico')

    nome = models.CharField(max_length=100, verbose_name="Nome Completo")

    telefone = models.CharField(max_length=20, blank=True, verbose_name="Telefone")

    condominio = models.ForeignKey(Condominio, on_delete=models.CASCADE, related_name='sindicos_perfil', verbose_name="Condomínio")

    def __str__(self):

        return f"{self.nome} ({self.usuario.username})"

    class Meta:

        verbose_name = "Síndico"

        verbose_name_plural = "Síndicos"

class Porteiro(models.Model):

    pass

    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='porteiro_perfil')

    nome = models.CharField(max_length=100, verbose_name="Nome Completo")

    condominio = models.ForeignKey(Condominio, on_delete=models.CASCADE, 

                                    related_name='porteiros', verbose_name="Condomínio")

    cargo = models.CharField(max_length=50, default='Porteiro', verbose_name="Cargo",

                              help_text="Ex: Porteiro, Zelador, Segurança")

    def __str__(self):

        return f"{self.nome} — {self.condominio.nome} ({self.cargo})"

    class Meta:

        verbose_name = "Porteiro / Acesso"

        verbose_name_plural = "Porteiros e Acessos"

class Zelador(models.Model):

    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='zelador_perfil')

    nome = models.CharField(max_length=100, verbose_name="Nome Completo")

    condominio = models.ForeignKey(Condominio, on_delete=models.CASCADE, 

                                    related_name='zeladores', verbose_name="Condomínio")

    def __str__(self):

        return f"{self.nome} — {self.condominio.nome}"

    class Meta:

        verbose_name = "Zelador"

        verbose_name_plural = "Zeladores"

class Morador(models.Model):

    condominio = models.ForeignKey(Condominio, on_delete=models.CASCADE, 

                                    verbose_name="Condomínio")

    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, 

                                    verbose_name="Conta de Acesso", related_name='morador')

    nome = models.CharField(max_length=100, verbose_name="Nome Completo")

    email = models.EmailField(verbose_name="E-mail", blank=True)

    cpf = models.CharField(max_length=14, verbose_name="CPF", blank=True)

    telefone = models.CharField(max_length=20, verbose_name="Telefone", blank=True)

    bloco = models.CharField(max_length=10, verbose_name="Bloco", blank=True)

    apartamento = models.CharField(max_length=10, verbose_name="Apartamento")

    STATUS_APROVACAO_CHOICES = [

        ('AGUARDANDO', 'Aguardando Aprovação'),

        ('APROVADO', 'Aprovado'),

        ('RECUSADO', 'Recusado'),

        ('INATIVO', 'Inativo'),

    ]

    status_aprovacao = models.CharField(

        max_length=20, 

        choices=STATUS_APROVACAO_CHOICES, 

        default='APROVADO', 

        verbose_name="Status de Aprovação"

    )

    def __str__(self):

        if self.bloco:

            return f"{self.bloco} - {self.apartamento} - {self.nome}"

        return f"{self.apartamento} - {self.nome}"

    class Meta:

        verbose_name = "Morador"

        verbose_name_plural = "Moradores"

        ordering = ['bloco', 'apartamento']

class Cobranca(models.Model):

    pass

    STATUS_CHOICES = [

        ('PENDENTE', '🟡 Pendente'),

        ('EM_ANALISE', '🟠 Em Análise'),

        ('PAGO', '🟢 Pago'),

        ('ATRASADO', '🔴 Atrasado'),

        ('CANCELADO', '⚫ Cancelado'),

    ]

    condominio = models.ForeignKey(Condominio, on_delete=models.CASCADE, 

                                    related_name='cobrancas', verbose_name="Condomínio")

    morador = models.ForeignKey(Morador, on_delete=models.CASCADE, 

                                 related_name='cobrancas', verbose_name="Morador")

    descricao = models.CharField(max_length=200, verbose_name="Descrição da Cobrança", default="Taxa Condominial")

    valor = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="Valor (R$)")

    data_vencimento = models.DateField(verbose_name="Data de Vencimento")

    data_pagamento = models.DateField(null=True, blank=True, verbose_name="Data do Pagamento")

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDENTE', verbose_name="Status")

    arquivo_boleto = models.FileField(upload_to='cobrancas/boletos/', null=True, blank=True, verbose_name="Arquivo do Boleto")

    comprovante = models.FileField(upload_to='cobrancas/comprovantes/', null=True, blank=True, verbose_name="Comprovante de Pagamento")

    chave_pix = models.CharField(max_length=255, null=True, blank=True, verbose_name="Chave PIX ou Link")

    data_criacao = models.DateTimeField(auto_now_add=True, verbose_name="Gerado em")

    def __str__(self):

        return f"{self.descricao} - {self.morador} ({self.get_status_display()})"

    class Meta:

        verbose_name = "Cobrança"

        verbose_name_plural = "Cobranças"

        ordering = ['-data_vencimento']

class Visitante(models.Model):

    condominio = models.ForeignKey(Condominio, on_delete=models.CASCADE,

                                    verbose_name="Condomínio",

                                    related_name='visitantes')

    nome_completo = models.CharField(max_length=100, verbose_name="Nome Completo")

    cpf = models.CharField(max_length=14, verbose_name="CPF", blank=True, null=True)

    data_nascimento = models.DateField(verbose_name="Data de Nascimento", blank=True, null=True)

    numero_casa = models.CharField(max_length=10, verbose_name="Número da Casa/Apto (Antigo)", blank=True)

    morador_responsavel = models.ForeignKey(Morador, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Morador Responsável")

    placa_veiculo = models.CharField(max_length=20, verbose_name="Placa do Veículo", blank=True)

    horario_chegada = models.DateTimeField(auto_now_add=True, verbose_name="Horário de Chegada")

    horario_saida = models.DateTimeField(null=True, blank=True, verbose_name="Horário de Saída")

    quem_autorizou = models.CharField(max_length=100, verbose_name="Quem Autorizou?", blank=True)

    observacoes = models.TextField(verbose_name="Observações", blank=True)

    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Porteiro Responsável")

    def __str__(self):

        return self.nome_completo

class Encomenda(models.Model):

    condominio = models.ForeignKey(Condominio, on_delete=models.CASCADE,

                                    verbose_name="Condomínio",

                                    related_name='encomendas')

    morador = models.ForeignKey(Morador, on_delete=models.CASCADE, verbose_name="Morador")

    data_chegada = models.DateTimeField(auto_now_add=True, verbose_name="Data de Chegada")

    volume = models.CharField(max_length=50, verbose_name="Volume")

    destinatario_alternativo = models.CharField(max_length=100, blank=True, verbose_name="Destinatário Externo (A/C)")

    entregue = models.BooleanField(default=False, verbose_name="Entregue?")

    data_entrega = models.DateTimeField(null=True, blank=True, verbose_name="Data da Entrega")

    quem_retirou = models.CharField(max_length=100, blank=True, verbose_name="Quem retirou?")

    documento_retirada = models.CharField(max_length=50, blank=True, verbose_name="Documento de quem retirou")

    notificado = models.BooleanField(default=False, verbose_name="Morador foi avisado?")

    porteiro_cadastro = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='cadastrou_encomenda')

    porteiro_entrega = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='entregou_encomenda')

    def __str__(self):

        return f"{self.volume} - {self.morador}"

class Solicitacao(models.Model):

    TIPOS_CHOICES = [
        ('RECLAMACAO', '📢 Reclamação'),
        ('MANUTENCAO', '🛠️ Manutenção'),
        ('MUDANCA', '🚚 Mudança'),
    ]

    STATUS_CHOICES = [

        ('PENDENTE', '🟡 Pendente'),

        ('EM_ANDAMENTO', '🔵 Em Andamento'),

        ('CONCLUIDO', '🟢 Concluído'),

        ('CANCELADO', '🔴 Cancelado'),

    ]

    tipo = models.CharField(max_length=20, choices=TIPOS_CHOICES, verbose_name="Tipo de Solicitação")

    descricao = models.TextField(verbose_name="Descrição do Pedido")

    condominio = models.ForeignKey(Condominio, on_delete=models.CASCADE,

                                    verbose_name="Condomínio",

                                    related_name='solicitacoes')

    morador = models.ForeignKey(Morador, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Morador Solicitante")

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDENTE', verbose_name="Status Atual")

    arquivo = models.FileField(upload_to='solicitacoes/%Y/%m/', blank=True, verbose_name="Foto/Vídeo")

    criado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, verbose_name="Registrado por")

    data_criacao = models.DateTimeField(auto_now_add=True, verbose_name="Data do Registro")

    resposta_admin = models.TextField(blank=True, verbose_name="Resposta da Administração")

    def __str__(self):

        return f"{self.get_tipo_display()} - {self.morador or 'Portaria'}"

    class Meta:

        verbose_name = "Solicitação / Ocorrência"

        verbose_name_plural = "Solicitações e Ocorrências"

class Aviso(models.Model):

    pass

    condominio = models.ForeignKey(Condominio, on_delete=models.CASCADE,

                                    verbose_name="Condomínio", related_name='avisos')

    titulo = models.CharField(max_length=200, verbose_name="Título")

    conteudo = models.TextField(verbose_name="Conteúdo")

    imagem = models.ImageField(upload_to='avisos/%Y/%m/', blank=True, verbose_name="Imagem")

    arquivo = models.FileField(upload_to='avisos/anexos/%Y/%m/', blank=True, verbose_name="Arquivo Anexo")

    data_publicacao = models.DateTimeField(auto_now_add=True, verbose_name="Data de Publicação")

    data_expiracao = models.DateField(null=True, blank=True, verbose_name="Data de Expiração")

    ativo = models.BooleanField(default=True, verbose_name="Ativo")

    criado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, verbose_name="Publicado por")

    def __str__(self):

        return self.titulo

    class Meta:

        verbose_name = "Aviso"

        verbose_name_plural = "Avisos"

        ordering = ['-data_publicacao']

class Notificacao(models.Model):

    pass

    TIPO_CHOICES = [

        ('aviso', '📢 Novo Aviso'),

        ('solicitacao', '📋 Nova Solicitação'),

        ('resposta_solicitacao', '💬 Resposta de Solicitação'),

        ('reserva', '📅 Reserva de Espaço'),

        ('ocorrencia', '🚨 Nova Ocorrência'),

        ('geral', '🔔 Notificação Geral'),

    ]

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notificacoes')

    condominio = models.ForeignKey('Condominio', on_delete=models.CASCADE, related_name='notificacoes', null=True, blank=True)

    tipo = models.CharField(max_length=30, choices=TIPO_CHOICES)

    mensagem = models.CharField(max_length=200)

    link = models.CharField(max_length=200, blank=True)

    lida = models.BooleanField(default=False)

    data_criacao = models.DateTimeField(auto_now_add=True)

    def __str__(self):

        return f"{self.get_tipo_display()} → {self.usuario.username}"

    class Meta:

        verbose_name = "Notificação"

        verbose_name_plural = "Notificações"

        ordering = ['-data_criacao']

class AreaComum(models.Model):

    pass

    condominio = models.ForeignKey(Condominio, on_delete=models.CASCADE,

                                    related_name='areas_comuns', verbose_name="Condomínio")

    nome = models.CharField(max_length=100, verbose_name="Nome do Espaço")

    descricao = models.TextField(blank=True, verbose_name="Descrição / Regras de Uso")

    imagem = models.ImageField(upload_to='areas_comuns/', blank=True, verbose_name="Foto do Espaço")

    capacidade = models.PositiveIntegerField(help_text="Capacidade máxima de pessoas", verbose_name="Capacidade")

    horario_abertura = models.TimeField(verbose_name="Horário de Abertura")

    horario_fechamento = models.TimeField(verbose_name="Horário de Fechamento")

    ativo = models.BooleanField(default=True)

    taxa_reserva = models.DecimalField(

        max_digits=10, decimal_places=2, default=0.00, 

        verbose_name="Taxa de Reserva (R$)",

        help_text="Valor cobrado automaticamente ao aprovar a reserva (0 = Grátis)"

    )

    def __str__(self):

        return f"{self.nome} — {self.condominio.nome}"

    class Meta:

        verbose_name = "Área Comum"

        verbose_name_plural = "Áreas Comuns"

        ordering = ['nome']

class Reserva(models.Model):

    pass

    STATUS_CHOICES = [

        ('PENDENTE', '🟡 Pendente'),

        ('APROVADA', '🟢 Aprovada'),

        ('RECUSADA', '🔴 Recusada'),

        ('CANCELADA', '⚫ Cancelada'),

    ]

    area = models.ForeignKey(AreaComum, on_delete=models.CASCADE,

                              related_name='reservas', verbose_name="Área Comum")

    morador = models.ForeignKey(Morador, on_delete=models.CASCADE,

                                 related_name='reservas', verbose_name="Morador")

    data = models.DateField(verbose_name="Data da Reserva")

    horario_inicio = models.TimeField(verbose_name="Horário de Início")

    horario_fim = models.TimeField(verbose_name="Horário de Término")

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDENTE',

                               verbose_name="Status")

    observacoes = models.TextField(blank=True, verbose_name="Observações")

    lista_convidados = models.TextField(
        blank=True, 
        null=True, 
        verbose_name="Lista de Convidados",
        help_text="Nomes dos convidados separados por vírgula."
    )

    motivo_recusa = models.TextField(blank=True, verbose_name="Motivo da Recusa")

    data_criacao = models.DateTimeField(auto_now_add=True, verbose_name="Data do Pedido")

    acesso_liberado = models.BooleanField(default=False, verbose_name="Acesso Liberado")

    nome_liberado = models.CharField(max_length=150, blank=True, verbose_name="Nome de quem acessou")

    bloco_apto_liberado = models.CharField(max_length=30, blank=True, verbose_name="Bloco/Apto liberado")

    documento_liberado = models.CharField(max_length=30, blank=True, verbose_name="RG/CPF de quem acessou")

    data_liberacao = models.DateTimeField(null=True, blank=True, verbose_name="Data/Hora da Liberação")

    def __str__(self):

        return f"{self.area.nome} — {self.data} ({self.get_status_display()})"

    class Meta:

        verbose_name = "Reserva"

        verbose_name_plural = "Reservas"

        ordering = ['-data', '-horario_inicio']

class Mensagem(models.Model):

    condominio = models.ForeignKey(Condominio, on_delete=models.CASCADE, related_name='mensagens')

    remetente = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='mensagens_enviadas', verbose_name="Remetente")

    destinatario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='mensagens_recebidas', verbose_name="Destinatário")

    conteudo = models.TextField(verbose_name="Memsagem")

    resposta_a = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL, related_name='respostas', verbose_name="Em resposta a")

    lida = models.BooleanField(default=False, verbose_name="Lida?")

    data_envio = models.DateTimeField(auto_now_add=True, verbose_name="Enviada em")

    def __str__(self):

        return f"De {self.remetente} para {self.destinatario} - {self.data_envio.strftime('%d/%m %H:%M')}"

    class Meta:

        verbose_name = "Mensagem"

        verbose_name_plural = "Mensagens"

        ordering = ['-data_envio']

class Ocorrencia(models.Model):

    STATUS_CHOICES = (

        ('REGISTRADA', 'Registrada'),

        ('EM_ANALISE', 'Em Análise'),

        ('RESOLVIDA', 'Resolvida')

    )

    condominio = models.ForeignKey(Condominio, on_delete=models.CASCADE, related_name='ocorrencias')

    autor = models.ForeignKey(Morador, on_delete=models.CASCADE, related_name='ocorrencias_registradas', verbose_name="Autor da Ocorrência")

    infrator = models.CharField(max_length=200, blank=True, verbose_name="Possível Infrator/Unidade")

    descricao = models.TextField(verbose_name="Descrição da Ocorrência")

    foto = models.FileField(upload_to='ocorrencias/%Y/%m/', blank=True, null=True, verbose_name="Foto/Prova")

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='REGISTRADA', verbose_name="Status")

    resposta_sindico = models.TextField(blank=True, verbose_name="Resposta do Síndico")

    data_registro = models.DateTimeField(auto_now_add=True, verbose_name="Data do Registro")

    advertencia_emitida = models.BooleanField(default=False, verbose_name="Advertência Emitida")

    def __str__(self):

        return f"Ocorrência {self.id} - {self.condominio.nome}"

    class Meta:

        verbose_name = "Ocorrência"

        verbose_name_plural = "Ocorrências"

        ordering = ['-data_registro']

class PushSubscription(models.Model):

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='push_subscriptions')

    endpoint = models.URLField(max_length=500)

    p256dh = models.CharField(max_length=200)

    auth = models.CharField(max_length=200)

    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:

        verbose_name = "Inscrição Web Push"

        verbose_name_plural = "Inscrições Web Push"

    def __str__(self):

        return f"Push Sub de {self.usuario.username}"

class DocumentoCondominio(models.Model):

    CATEGORIA_CHOICES = (

        ('CONVENCAO', 'Convenção'),

        ('REGIMENTO', 'Regimento Interno'),

        ('ATA', 'Ata de Assembleia'),

        ('FINANCEIRO', 'Relatório Financeiro'),

        ('OUTROS', 'Outros'),

    )

    condominio = models.ForeignKey(Condominio, on_delete=models.CASCADE, related_name='documentos')

    titulo = models.CharField(max_length=200, verbose_name="Título do Documento")

    categoria = models.CharField(max_length=20, choices=CATEGORIA_CHOICES, default='OUTROS', verbose_name="Categoria")

    arquivo = models.FileField(upload_to='documentos/%Y/%m/', verbose_name="Arquivo")

    data_upload = models.DateTimeField(auto_now_add=True, verbose_name="Data de Upload")

    def __str__(self):

        return f"{self.titulo} — {self.condominio.nome}"

    class Meta:

        verbose_name = "Documento"

        verbose_name_plural = "Documentos"

        ordering = ['-data_upload']

class TarefaSindico(models.Model):

    condominio = models.ForeignKey(Condominio, on_delete=models.CASCADE, related_name='tarefas_sindico')

    descricao = models.CharField(max_length=255, verbose_name="Descrição da Tarefa")

    concluida = models.BooleanField(default=False, verbose_name="Concluída")

    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:

        verbose_name = "Tarefa do Síndico"

        verbose_name_plural = "Tarefas do Síndico"

        ordering = ['concluida', '-criado_em']

    def __str__(self):

        return f"{self.condominio.nome} - {self.descricao[:30]}"

class FeedbackMorador(models.Model):

    TIPOS_CHOICES = [

        ('Sugestão', 'Sugestão'),

        ('Elogio', 'Elogio'),

        ('Crítica', 'Crítica'),

    ]

    condominio = models.ForeignKey(Condominio, on_delete=models.CASCADE, related_name='feedbacks')

    morador = models.ForeignKey(Morador, on_delete=models.SET_NULL, null=True, blank=True, related_name='feedbacks')

    tipo = models.CharField(max_length=20, choices=TIPOS_CHOICES)

    assunto = models.CharField(max_length=150)

    descricao = models.TextField()

    foto = models.FileField(upload_to='feedbacks/%Y/%m/', blank=True, null=True)

    data_envio = models.DateTimeField(auto_now_add=True)

    anonimo = models.BooleanField(default=False)

    lido_pela_gestao = models.BooleanField(default=False)

    def __str__(self):

        return f"{self.tipo} - {self.assunto}"

    class Meta:

        verbose_name = "Feedback / Sugestão"

        verbose_name_plural = "Feedbacks e Sugestões"

        ordering = ['-data_envio']

def validate_foto_conclusao(value):
    from django.core.exceptions import ValidationError
    if value.size > 5242880:
        raise ValidationError("O tamanho máximo da foto é 5MB")

class OrdemServico(models.Model):
    STATUS_CHOICES = (
        ('Pendente', 'Pendente'),
        ('Em Andamento', 'Em Andamento'),
        ('Concluída', 'Concluída'),
    )
    condominio = models.ForeignKey('Condominio', on_delete=models.CASCADE, null=True, blank=True)
    zelador = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    solicitacao_origem = models.ForeignKey('Solicitacao', on_delete=models.SET_NULL, null=True, blank=True)
    titulo = models.CharField(max_length=200)
    descricao = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Pendente')
    feedback_texto = models.TextField(blank=True, null=True)
    foto_conclusao = models.ImageField(upload_to='os_zelador_conclusao/', blank=True, null=True, validators=[validate_foto_conclusao])
    data_criacao = models.DateTimeField(auto_now_add=True)
    data_conclusao = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.titulo

from django.db.models.signals import post_save
from django.dispatch import receiver

@receiver(post_save, sender=Solicitacao)
def triagem_inteligente_solicitacao(sender, instance, created, **kwargs):
    update_fields = kwargs.get('update_fields')
    if created:
        if instance.tipo == 'MANUTENCAO':
            OrdemServico.objects.create(
                condominio=instance.condominio,
                solicitacao_origem=instance,
                titulo=f"Manutenção Automática - {instance.get_tipo_display()}",
                descricao=instance.descricao,
                status='Pendente'
            )
    else:
        if update_fields is not None and 'status' not in update_fields:
            return
        # Sincronização: Síndico altera Solicitação -> Atualiza O.S.
        status_map = {
            'PENDENTE': 'Pendente',
            'EM_ANDAMENTO': 'Em Andamento',
            'CONCLUIDO': 'Concluída',
            'CANCELADO': 'Concluída'
        }
        novo_status = status_map.get(instance.status)
        if novo_status:
            OrdemServico.objects.filter(solicitacao_origem=instance).update(status=novo_status)

@receiver(post_save, sender=OrdemServico)
def sync_os_to_solicitacao(sender, instance, created, **kwargs):
    update_fields = kwargs.get('update_fields')
    if update_fields is not None and 'status' not in update_fields:
        return
    # Sincronização: Zelador altera O.S. -> Atualiza Solicitação
    if instance.solicitacao_origem:
        status_map = {
            'Pendente': 'PENDENTE',
            'Em Andamento': 'EM_ANDAMENTO',
            'Concluída': 'CONCLUIDO'
        }
        novo_status = status_map.get(instance.status)
        if novo_status:
            Solicitacao.objects.filter(id=instance.solicitacao_origem.id).update(status=novo_status)

@receiver(post_save, sender=OrdemServico)
def notificar_zelador_nova_os(sender, instance, created, **kwargs):
    if created and instance.condominio:
        from django.contrib.auth import get_user_model
        from .utils import disparar_push_individual
        User = get_user_model()
        zeladores = User.objects.filter(tipo_usuario='zelador', condominios=instance.condominio)
        for zelador in zeladores:
            if instance.zelador == zelador:
                continue
            Notificacao.objects.create(
                usuario=zelador,
                condominio=instance.condominio,
                tipo='solicitacao',
                mensagem=f'Nova O.S. (Ordem de Serviço): {instance.titulo}',
                link='/zelador/os/'
            )
            disparar_push_individual(
                zelador,
                titulo='🔧 Nova Ordem de Serviço',
                mensagem=f'{instance.titulo}',
                link='/zelador/os/',
                condominio=instance.condominio,
            )

@receiver(post_save, sender=DocumentoCondominio)
def notificar_moradores_novo_documento(sender, instance, created, **kwargs):
    if not created or not instance.condominio:
        return
    moradores = list(
        Morador.objects.select_related('usuario')
        .filter(condominio=instance.condominio)
        .exclude(usuario__isnull=True)
    )
    notificacoes = [
        Notificacao(
            usuario=morador.usuario,
            condominio=instance.condominio,
            tipo='aviso',
            mensagem=f'O documento {instance.titulo} foi adicionado pelo Síndico.',
            link='/morador/documentos/',
            lida=False,
        )
        for morador in moradores
    ]
    if notificacoes:
        Notificacao.objects.bulk_create(notificacoes)

    moradores_push = [
        morador.usuario
        for morador in moradores
        if morador.status_aprovacao == 'APROVADO'
        and morador.usuario
        and morador.usuario.is_active
    ]
    if moradores_push:
        from .utils import disparar_push_em_lote, obter_icone_push_condominio

        disparar_push_em_lote(
            usuarios=moradores_push,
            titulo='Novo Documento Oficial',
            mensagem=f'O documento "{instance.titulo}" foi publicado na Central de Documentos.',
            link='/morador/documentos/',
            condominio=instance.condominio,
            icon=obter_icone_push_condominio(instance.condominio),
            tag=f'documento-{instance.id}',
        )

from .models_zelador import *

# ----------------------------------------------------
# NOVO MÓDULO: VOTAÇÃO ONLINE / ASSEMBLEIA DIGITAL
# ----------------------------------------------------
from django.db.models import UniqueConstraint

class Pauta(models.Model):
    condominio = models.ForeignKey(Condominio, on_delete=models.CASCADE, related_name='pautas', verbose_name="Condomínio")
    titulo = models.CharField(max_length=200, verbose_name="Título da Pauta")
    descricao = models.TextField(verbose_name="Descrição / Conteúdo")
    data_inicio = models.DateTimeField(verbose_name="Data de Início")
    data_fim = models.DateTimeField(verbose_name="Data de Fim")
    voto_secreto = models.BooleanField(default=False, verbose_name="Votação Secreta")
    criado_em = models.DateTimeField(auto_now_add=True, verbose_name="Criado em")
    
    abrangencia = models.CharField(
        max_length=20, 
        choices=[('GERAL', 'Todos os Moradores'), ('BLOCO', 'Por Bloco'), ('MANUAL', 'Seleção Manual')], 
        default='GERAL'
    )
    bloco_alvo = models.CharField(max_length=10, blank=True, null=True)
    votos_autorizados = models.ManyToManyField('Morador', blank=True, related_name='pautas_permitidas')

    def __str__(self):
        return f"{self.titulo} - {self.condominio.nome}"

    class Meta:
        verbose_name = "Pauta de Votação"
        verbose_name_plural = "Pautas de Votação"
        ordering = ['-criado_em']

class Opcao(models.Model):
    pauta = models.ForeignKey(Pauta, on_delete=models.CASCADE, related_name='opcoes', verbose_name="Pauta")
    texto = models.CharField(max_length=200, verbose_name="Opção de Voto")

    def __str__(self):
        return f"{self.texto} (Pauta: {self.pauta.titulo})"

    class Meta:
        verbose_name = "Opção de Voto"
        verbose_name_plural = "Opções de Voto"

class Voto(models.Model):
    pauta = models.ForeignKey(Pauta, on_delete=models.CASCADE, related_name='votos', verbose_name="Pauta")
    morador = models.ForeignKey(Morador, on_delete=models.CASCADE, related_name='votos', verbose_name="Morador")
    opcao_escolhida = models.ForeignKey(Opcao, on_delete=models.CASCADE, related_name='votos', verbose_name="Opção Escolhida")
    bloco = models.CharField(max_length=10, verbose_name="Bloco", blank=True)
    apartamento = models.CharField(max_length=10, verbose_name="Apartamento")
    data_voto = models.DateTimeField(auto_now_add=True, verbose_name="Data do Voto")

    def __str__(self):
        bloco_str = f" - Bloco {self.bloco}" if self.bloco else ""
        return f"Voto do Apto {self.apartamento}{bloco_str} na pauta {self.pauta.titulo}"

    class Meta:
        verbose_name = "Voto"
        verbose_name_plural = "Votos"
        constraints = [
            UniqueConstraint(fields=['pauta', 'bloco', 'apartamento'], name='unique_pauta_unidade_fisica')
        ]
