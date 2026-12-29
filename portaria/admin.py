from django.contrib import admin

from django.contrib.auth import get_user_model

from django.contrib.auth.models import Group

from django.contrib.auth.admin import UserAdmin as BaseUserAdmin, GroupAdmin as BaseGroupAdmin

from django.utils.html import format_html

from import_export import resources

from unfold.admin import ModelAdmin

from unfold.contrib.import_export.forms import ExportForm, ImportForm

from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

from .models import (

    Condominio, Sindico, Porteiro, Zelador, Visitante, Morador, Encomenda, Solicitacao, Aviso, Notificacao, AreaComum, Reserva, Cobranca, Mensagem, Ocorrencia, DocumentoCondominio

)

from .forms import CustomUserChangeForm, CustomUserCreationForm, SindicoAdminForm

from django.db import models as dj_models

from .utils import resolver_condominio_ativo

from .pwa_sindico import validar_logo_pwa_sindico

from .validators import validar_upload_documento, validar_upload_imagem


def _renderizar_preview_pwa_usuario(usuario):
    if not usuario or not getattr(usuario, 'pk', None) or not getattr(usuario, 'pwa_token', None):
        return format_html(
            '<span style="color:#94a3b8;font-size:12px;">'
            'Pré-visualização disponível após salvar (padrão automático: KS Gestão).'
            '</span>'
        )
    branding = usuario.get_pwa_branding()
    origem = 'Personalizado' if branding['has_custom_logo'] else 'Padrão (KS Gestão)'
    return format_html(
        '<div style="display:inline-flex;align-items:center;gap:12px;padding:8px 12px;'
        'border-radius:12px;border:1px solid rgba(148,163,184,0.35);background:rgba(15,23,42,0.06);">'
        '<img src="{}" alt="Ícone PWA" width="48" height="48" '
        'style="width:48px;height:48px;border-radius:12px;object-fit:cover;'
        'box-shadow:0 2px 8px rgba(15,23,42,0.18);">'
        '<div style="line-height:1.35;">'
        '<div style="font-weight:600;font-size:13px;">{}</div>'
        '<div style="font-size:11px;color:#64748b;">Ícone ativo: {}</div>'
        '</div></div>',
        branding['icon_180_url'],
        branding['short_name'],
        origem,
    )


def _aplicar_validador_upload_field(db_field, formfield):
    if formfield is None:
        return formfield
    if isinstance(db_field, dj_models.ImageField):
        formfield.validators.append(validar_upload_imagem)
    elif isinstance(db_field, dj_models.FileField):
        if db_field.model.__name__ == 'DocumentoCondominio':
            formfield.validators.append(lambda f: validar_upload_documento(f, max_mb=10))
        else:
            formfield.validators.append(validar_upload_documento)
    return formfield

User = get_user_model()

admin.site.unregister(Group)

class TenantAdminMixin:

    pass

    def get_queryset(self, request):

        qs = super().get_queryset(request)

        if request.user.is_superuser:

            return qs                    

        condominio_ativo = resolver_condominio_ativo(request)

        if condominio_ativo:

            return qs.filter(condominio=condominio_ativo)

        return qs.none()

    def save_model(self, request, obj, form, change):

        if not change and not request.user.is_superuser:

            if hasattr(obj, 'condominio_id') and obj.condominio_id is None:

                obj.condominio = resolver_condominio_ativo(request)

        super().save_model(request, obj, form, change)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):

        if not request.user.is_superuser:

            condominio_ativo = resolver_condominio_ativo(request)

            if db_field.name == "morador":

                kwargs["queryset"] = (

                    Morador.objects.filter(condominio=condominio_ativo)

                    if condominio_ativo else Morador.objects.none()

                )

            if db_field.name == "condominio":

                kwargs["queryset"] = (

                    Condominio.objects.filter(id=condominio_ativo.id)

                    if condominio_ativo else Condominio.objects.none()

                )

        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def formfield_for_dbfield(self, db_field, request, **kwargs):

        formfield = super().formfield_for_dbfield(db_field, request, **kwargs)

        return _aplicar_validador_upload_field(db_field, formfield)

    def has_module_permission(self, request):

        if request.user.is_superuser:

            return True

        return super().has_module_permission(request)

from unfold.admin import ModelAdmin, StackedInline, TabularInline

class MoradorInline(StackedInline):

    model = Morador

    extra = 0

    can_delete = False

    autocomplete_fields = ['condominio']

class SindicoUserInline(TabularInline):

    model = User.condominios.through

    extra = 0

    can_delete = True

    verbose_name = "Síndico"

    verbose_name_plural = "Síndicos"

    readonly_fields = ('customuser',)

    def get_queryset(self, request):

        return super().get_queryset(request).filter(customuser__tipo_usuario='sindico')

    def has_add_permission(self, request, obj=None):

        return False

class PorteiroUserInline(TabularInline):

    model = User.condominios.through

    extra = 0

    can_delete = True

    verbose_name = "Porteiro"

    verbose_name_plural = "Porteiros"

    readonly_fields = ('customuser',)

    def get_queryset(self, request):

        return super().get_queryset(request).filter(customuser__tipo_usuario='porteiro')

    def has_add_permission(self, request, obj=None):

        return False

class ZeladorUserInline(TabularInline):

    model = User.condominios.through

    extra = 0

    can_delete = True

    verbose_name = "Zelador"

    verbose_name_plural = "Zeladores"

    readonly_fields = ('customuser',)

    def get_queryset(self, request):

        return super().get_queryset(request).filter(customuser__tipo_usuario='zelador')

    def has_add_permission(self, request, obj=None):

        return False

class MoradorUserInline(TabularInline):

    model = User.condominios.through

    extra = 0

    can_delete = True

    verbose_name = "Morador"

    verbose_name_plural = "Moradores"

    readonly_fields = ('customuser',)

    def get_queryset(self, request):

        return super().get_queryset(request).filter(customuser__tipo_usuario='morador')

    def has_add_permission(self, request, obj=None):

        return False

@admin.register(User)

class UserAdmin(BaseUserAdmin, ModelAdmin):

    form = CustomUserChangeForm

    add_form = CustomUserCreationForm

    change_password_form = AdminPasswordChangeForm

    filter_horizontal = ('groups', 'condominios')

    list_display = ('username', 'get_nome_completo', 'email', 'tipo_usuario', 'get_condominios_list', 'is_active')

    list_filter = ('condominios', 'tipo_usuario', 'is_active')

    search_fields = ('username', 'first_name', 'last_name', 'email', 'morador__nome', 'sindico__nome', 'porteiro_perfil__nome', 'zelador_perfil__nome', 'morador__cpf')

    ordering = ('username',)

    inlines = [MoradorInline]

    fieldsets = (

        (None, {'fields': ('username', 'password')}),

        ('Classificação', {'fields': ('tipo_usuario', 'condominios')}),

        ('Personalização do PWA (Síndico)', {'fields': ('pwa_nome', 'pwa_logo', 'pwa_icon_preview')}),

        ('Informações Pessoais', {'fields': ('first_name', 'last_name', 'email')}),

        ('Permissões', {'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}),

        ('Datas', {'fields': ('last_login', 'date_joined')}),

    )

    add_fieldsets = (

        (None, {

            'classes': ('wide',),

            'fields': ('username', 'password1', 'password2'),

        }),

        ('Classificação', {

            'classes': ('wide',),

            'fields': ('tipo_usuario', 'condominios'),

        }),

        ('Personalização do PWA (Síndico)', {

            'classes': ('wide',),

            'fields': ('pwa_nome', 'pwa_logo'),

        }),

    )

    def pwa_icon_preview(self, obj):

        return _renderizar_preview_pwa_usuario(obj)

    pwa_icon_preview.short_description = 'Prévia do Ícone PWA'

    def get_readonly_fields(self, request, obj=None):

        readonly = list(super().get_readonly_fields(request, obj=obj))

        if request.user.is_superuser and 'pwa_icon_preview' not in readonly:

            readonly.append('pwa_icon_preview')

        return tuple(readonly)

    def get_fieldsets(self, request, obj=None):

        fieldsets = super().get_fieldsets(request, obj=obj)

        if request.user.is_superuser:

            return fieldsets

        return tuple(
            (name, opts) for name, opts in fieldsets
            if name != 'Personalização do PWA (Síndico)'
        )

    def get_form(self, request, obj=None, **kwargs):

        if not request.user.is_superuser:

            exclude = list(kwargs.get('exclude') or [])

            for campo in ('pwa_nome', 'pwa_logo'):

                if campo not in exclude:

                    exclude.append(campo)

            kwargs['exclude'] = exclude

        return super().get_form(request, obj=obj, **kwargs)

    def formfield_for_dbfield(self, db_field, request, **kwargs):

        formfield = super().formfield_for_dbfield(db_field, request, **kwargs)

        if db_field.name == 'pwa_logo' and formfield is not None:

            if validar_logo_pwa_sindico not in formfield.validators:

                formfield.validators.append(validar_logo_pwa_sindico)

        return formfield

    def get_condominios_list(self, obj):

        return ", ".join([c.nome for c in obj.condominios.all()])

    get_condominios_list.short_description = 'Condomínios'

    def get_nome_completo(self, obj):
        if hasattr(obj, 'morador') and obj.morador:
            return obj.morador.nome
        if hasattr(obj, 'sindico') and obj.sindico:
            return obj.sindico.nome
        if hasattr(obj, 'porteiro_perfil') and obj.porteiro_perfil:
            return obj.porteiro_perfil.nome
        if hasattr(obj, 'zelador_perfil') and obj.zelador_perfil:
            return obj.zelador_perfil.nome
        return obj.get_full_name() or obj.first_name

    get_nome_completo.short_description = 'Nome Completo'

    def get_queryset(self, request):

        qs = super().get_queryset(request)

        if request.user.is_superuser:

            return qs

        condominio_ativo = resolver_condominio_ativo(request)

        if condominio_ativo:

            return qs.filter(condominios=condominio_ativo)

        return qs.none()

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        obj = form.instance
        if obj.tipo_usuario == 'morador':
            for cond in obj.condominios.all():
                if not Morador.objects.filter(usuario=obj, condominio=cond).exists():
                    Morador.objects.create(
                        usuario=obj,
                        condominio=cond,
                        nome=obj.first_name or obj.username,
                        email=obj.email,
                        apartamento='N/A'
                    )
        elif obj.tipo_usuario == 'porteiro':
            for cond in obj.condominios.all():
                if not Porteiro.objects.filter(usuario=obj, condominio=cond).exists():
                    Porteiro.objects.create(
                        usuario=obj,
                        condominio=cond,
                        nome=obj.first_name or obj.username
                    )
        elif obj.tipo_usuario == 'zelador':
            for cond in obj.condominios.all():
                if not Zelador.objects.filter(usuario=obj, condominio=cond).exists():
                    Zelador.objects.create(
                        usuario=obj,
                        condominio=cond,
                        nome=obj.first_name or obj.username
                    )

@admin.register(Group)

class GroupAdmin(BaseGroupAdmin, ModelAdmin):

    pass

class DocumentoInline(TabularInline):

    model = DocumentoCondominio

    extra = 0

    can_delete = True

    verbose_name = "Documento Oficial"

    verbose_name_plural = "Documentos Oficiais"

    fields = ('titulo', 'categoria', 'arquivo', 'data_upload')

    readonly_fields = ('data_upload',)

    def formfield_for_dbfield(self, db_field, request, **kwargs):

        formfield = super().formfield_for_dbfield(db_field, request, **kwargs)

        return _aplicar_validador_upload_field(db_field, formfield)

@admin.register(Condominio)

class CondominioAdmin(ModelAdmin):

    list_display = ('nome', 'endereco', 'cnpj', 'telefone', 'get_status_ativo', 'data_criacao')

    list_filter = ('ativo',)

    search_fields = ('nome', 'endereco', 'cnpj')

    list_editable = ()

    inlines = [SindicoUserInline, ZeladorUserInline, PorteiroUserInline, MoradorUserInline, DocumentoInline]

    def formfield_for_dbfield(self, db_field, request, **kwargs):

        formfield = super().formfield_for_dbfield(db_field, request, **kwargs)

        return _aplicar_validador_upload_field(db_field, formfield)

    def get_status_ativo(self, obj):

        color = "#22c55e" if obj.ativo else "#ef4444"

        label = "Ativo" if obj.ativo else "Inativo"

        return format_html(

            '<span style="color: {}; font-weight: bold;">● {}</span>',

            color,

            label

        )

    get_status_ativo.short_description = 'Status'

@admin.register(Sindico)

class SindicoAdmin(TenantAdminMixin, ModelAdmin):

    form = SindicoAdminForm

    list_display = ('nome', 'usuario', 'telefone', 'get_condominios')

    search_fields = ('nome', 'usuario__username')

    def pwa_icon_preview(self, obj):

        usuario = getattr(obj, 'usuario', None) if obj and obj.pk else None

        return _renderizar_preview_pwa_usuario(usuario)

    pwa_icon_preview.short_description = 'Prévia do Ícone PWA'

    def get_fieldsets(self, request, obj=None):

        base = (
            ('Dados do Síndico', {'fields': ('usuario', 'nome', 'telefone', 'condominio')}),
        )

        if request.user.is_superuser:

            return base + (
                ('Personalização do PWA (Síndico)', {'fields': ('pwa_nome', 'pwa_logo', 'pwa_icon_preview')}),
            )

        return base

    def get_readonly_fields(self, request, obj=None):

        readonly = list(super().get_readonly_fields(request, obj=obj))

        if request.user.is_superuser and 'pwa_icon_preview' not in readonly:

            readonly.append('pwa_icon_preview')

        return tuple(readonly)

    def get_form(self, request, obj=None, **kwargs):

        form_cls = super().get_form(request, obj=obj, **kwargs)

        if not request.user.is_superuser:

            class SindicoRestrictedForm(form_cls):

                def __init__(self, *args, **fkwargs):

                    super().__init__(*args, **fkwargs)

                    self.fields.pop('pwa_nome', None)

                    self.fields.pop('pwa_logo', None)

            return SindicoRestrictedForm

        return form_cls

    def save_model(self, request, obj, form, change):

        super().save_model(request, obj, form, change)

        if request.user.is_superuser and hasattr(form, 'save_pwa_branding'):

            form.save_pwa_branding(obj)

    def get_condominios(self, obj):

        return obj.condominio.nome if obj.condominio else ""

    get_condominios.short_description = 'Condomínio'

@admin.register(Zelador)

class ZeladorAdmin(TenantAdminMixin, ModelAdmin):

    list_display = ('nome', 'usuario', 'condominio')

    list_filter = ('condominio',)

    search_fields = ('nome', 'usuario__username', 'condominio__nome')

    autocomplete_fields = ('usuario', 'condominio')

@admin.register(Porteiro)

class PorteiroAdmin(TenantAdminMixin, ModelAdmin):

    list_display = ('nome', 'usuario', 'condominio', 'cargo')

    list_filter = ('condominio', 'cargo')

    search_fields = ('nome', 'usuario__username', 'condominio__nome')

    autocomplete_fields = ('usuario', 'condominio')

class MoradorResource(resources.ModelResource):

    class Meta:

        model = Morador

        fields = ('nome', 'cpf', 'bloco', 'apartamento', 'telefone', 'email')

        import_id_fields = ('cpf',)

@admin.register(Morador)

class MoradorAdmin(TenantAdminMixin, ModelAdmin):

    resource_class = MoradorResource

    import_form_class = ImportForm

    export_form_class = ExportForm

    list_display = ('nome', 'condominio', 'bloco', 'apartamento', 'get_usuario_status')

    list_filter = ('condominio', 'bloco')

    search_fields = ('nome', 'apartamento', 'cpf', 'email')

    ordering = ('condominio', 'bloco', 'apartamento')

    def get_usuario_status(self, obj):

        if obj.usuario:

            if obj.usuario.is_active:

                return format_html('<span style="color: green;">{}</span>', 'Ativo')

            return format_html('<span style="color: orange;">{}</span>', 'Inativo')

        return format_html('<span style="color: gray;">{}</span>', 'Sem Login')

    get_usuario_status.short_description = 'Status'

    def save_model(self, request, obj, form, change):

        if not obj.pk and not obj.usuario:

            username = f"{obj.nome.split()[0].lower()}.{obj.apartamento}"

            if obj.bloco:

                username += f".{obj.bloco.lower()}"

            base_username = username

            counter = 1

            while User.objects.filter(username=username).exists():

                username = f"{base_username}{counter}"

                counter += 1

            user = User.objects.create_user(

                username=username,

                password='Mudar@123',

                first_name=obj.nome.split()[0] if obj.nome else '',

                email=obj.email or '',

                tipo_usuario='morador'

            )

            cond = obj.condominio if obj.condominio else resolver_condominio_ativo(request)

            if cond:

                user.condominios.add(cond)

            obj.usuario = user

            from django.contrib import messages

            messages.success(request, f"Conta criada automaticamente: Login = '{username}' | Senha = 'Mudar@123'")

        super().save_model(request, obj, form, change)

@admin.register(Visitante)

class VisitanteAdmin(TenantAdminMixin, ModelAdmin):

    list_display = ('nome_completo', 'condominio', 'morador_responsavel', 'horario_chegada')

    list_filter = ('condominio',)

    search_fields = ('nome_completo', 'cpf')

    autocomplete_fields = ['morador_responsavel', 'condominio']

@admin.register(Encomenda)

class EncomendaAdmin(TenantAdminMixin, ModelAdmin):

    list_display = ('id', 'morador', 'condominio', 'entregue', 'data_chegada')

    list_filter = ('condominio', 'entregue')

    search_fields = ('morador__nome',)

    autocomplete_fields = ['morador', 'condominio']

@admin.register(Solicitacao)

class SolicitacaoAdmin(TenantAdminMixin, ModelAdmin):

    list_display = ('id', 'tipo', 'morador', 'condominio', 'status', 'data_criacao')

    list_filter = ('condominio', 'status', 'tipo')

    search_fields = ('descricao', 'morador__nome')

    autocomplete_fields = ['morador', 'condominio']

@admin.register(Cobranca)

class CobrancaAdmin(TenantAdminMixin, ModelAdmin):

    list_display = ('descricao', 'condominio', 'morador', 'valor', 'data_vencimento', 'get_status_html')

    list_filter = ('condominio', 'status', 'data_vencimento')

    search_fields = ('descricao', 'morador__nome', 'morador__apartamento')

    autocomplete_fields = ['morador', 'condominio']

    def get_status_html(self, obj):

        cores = {

            'PENDENTE': 'orange',

            'PAGO': 'green',

            'ATRASADO': 'red',

            'CANCELADO': 'gray',

        }

        cor = cores.get(obj.status, 'black')

        from django.utils.html import format_html

        return format_html(

            '<span style="color: {}; font-weight: bold;">{}</span>',

            cor,

            obj.get_status_display()

        )

    get_status_html.short_description = 'Status'

@admin.register(Mensagem)

class MensagemAdmin(TenantAdminMixin, ModelAdmin):

    list_display = ('id', 'condominio', 'remetente', 'destinatario', 'data_envio', 'lida')

    list_filter = ('condominio', 'lida', 'data_envio')

    search_fields = ('remetente__username', 'destinatario__username', 'conteudo')

    autocomplete_fields = ['remetente', 'destinatario', 'condominio']

@admin.register(Ocorrencia)

class OcorrenciaAdmin(TenantAdminMixin, ModelAdmin):

    list_display = ('id', 'condominio', 'autor', 'status', 'data_registro')

    list_filter = ('condominio', 'status', 'data_registro')

    search_fields = ('autor__nome', 'infrator', 'descricao')

    autocomplete_fields = ['autor', 'condominio']

@admin.register(DocumentoCondominio)

class DocumentoCondominioAdmin(TenantAdminMixin, ModelAdmin):

    list_display = ('titulo', 'condominio', 'categoria', 'data_upload')

    list_filter = ('condominio', 'categoria')

    search_fields = ('titulo', 'condominio__nome')

    autocomplete_fields = ['condominio']

