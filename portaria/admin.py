from django.contrib import admin, messages

from django.contrib.auth import get_user_model

from django.contrib.auth.models import Group

from django.contrib.auth.admin import UserAdmin as BaseUserAdmin, GroupAdmin as BaseGroupAdmin

from django.urls import reverse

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
            '<span style="color:#94a3b8;font-size:12px;">{}</span>',
            'Pré-visualização disponível após salvar (padrão automático: KS Gestão).',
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

    extra = 1

    max_num = 1

    can_delete = False

    autocomplete_fields = ['condominio']

    verbose_name = "Ficha de Morador"

    verbose_name_plural = "Ficha de Morador"

    def get_extra(self, request, obj=None, **kwargs):

        if obj is None or not getattr(obj, 'pk', None) or Morador.objects.filter(usuario=obj).exists():

            return 0

        return 1


class MoradorSindicoInline(MoradorInline):

    verbose_name = "Ficha de Morador (opcional)"

    verbose_name_plural = "Ficha de Morador (opcional — preencha apenas se o síndico também morar no condomínio)"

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

    filter_horizontal = ('condominios',)

    list_display = ('username', 'get_nome_completo', 'email', 'tipo_usuario', 'get_condominios_list', 'is_active')

    list_filter = ('condominios', 'tipo_usuario', 'is_active')

    search_fields = ('username', 'first_name', 'last_name', 'email', 'morador__nome', 'sindico__nome', 'porteiro_perfil__nome', 'zelador_perfil__nome', 'morador__cpf')

    ordering = ('username',)

    inlines = [MoradorInline]

    readonly_fields = ('last_login', 'date_joined')

    fieldsets = (

        ('Identificação e Contato', {
            'fields': ('username', 'first_name', 'last_name', 'email', 'is_active', 'password'),
        }),

        ('Função e Acesso', {
            'fields': ('tipo_usuario', 'condominios'),
        }),

        ('Informações do Sistema', {
            'classes': ('collapse',),
            'fields': ('receber_push', 'last_login', 'date_joined'),
        }),

    )

    add_fieldsets = (

        ('Identificação e Contato', {
            'classes': ('wide',),
            'fields': ('username', 'first_name', 'last_name', 'email', 'password1', 'password2'),
        }),

        ('Função e Acesso', {
            'classes': ('wide',),
            'fields': ('tipo_usuario', 'condominios'),
        }),

    )

    def get_inline_instances(self, request, obj=None):

        if obj is None:

            return []

        tem_morador = Morador.objects.filter(usuario=obj).exists()

        if obj.tipo_usuario == 'sindico':

            return [MoradorSindicoInline(self.model, self.admin_site)]

        if obj.tipo_usuario == 'morador' or tem_morador:

            return [MoradorInline(self.model, self.admin_site)]

        return []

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

    def save_model(self, request, obj, form, change):

        prev_tipo = None

        if change and obj.pk:

            prev_tipo = User.objects.filter(pk=obj.pk).values_list('tipo_usuario', flat=True).first()

            if prev_tipo == 'admin' and obj.tipo_usuario != 'admin':

                if obj.pk == request.user.pk:

                    obj.tipo_usuario = 'admin'

                    obj.is_staff = True

                    obj.is_superuser = True

                    messages.warning(
                        request,
                        "Não é possível rebaixar sua própria conta de Administrador SaaS para evitar bloqueio acidental.",
                    )

                else:

                    obj.is_staff = False

                    obj.is_superuser = False

        obj._prev_tipo_usuario = prev_tipo

        super().save_model(request, obj, form, change)

        if change and prev_tipo == 'sindico' and obj.tipo_usuario != 'sindico':

            Sindico.objects.filter(usuario=obj).delete()

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        obj = form.instance
        cond_ids = list(obj.condominios.values_list('id', flat=True))
        cond_principal = obj.condominios.first()
        nome_completo = (obj.get_full_name() or obj.first_name or obj.username).strip()
        changed_data = set(getattr(form, 'changed_data', []) or [])

        if obj.tipo_usuario == 'sindico':
            if cond_principal:
                sindico_perfil = Sindico.objects.filter(usuario=obj).first()
                if sindico_perfil is None:
                    Sindico.objects.create(
                        usuario=obj,
                        condominio=cond_principal,
                        nome=nome_completo,
                    )
                elif sindico_perfil.condominio_id not in cond_ids:
                    sindico_perfil.condominio = cond_principal
                    sindico_perfil.save(update_fields=['condominio'])

            morador_sindico = Morador.objects.filter(usuario=obj).first()
            if morador_sindico and morador_sindico.condominio_id:
                obj.condominios.add(morador_sindico.condominio)

        elif obj.tipo_usuario == 'morador':
            morador_perfil = Morador.objects.filter(usuario=obj).first()
            if morador_perfil is None:
                if cond_principal:
                    Morador.objects.create(
                        usuario=obj,
                        condominio=cond_principal,
                        nome=nome_completo,
                        email=obj.email or '',
                        apartamento='N/A',
                    )
            else:
                atualizar = []
                if 'condominios' in changed_data and cond_principal and morador_perfil.condominio_id != cond_principal.id:
                    morador_perfil.condominio = cond_principal
                    atualizar.append('condominio')
                elif morador_perfil.condominio_id and morador_perfil.condominio_id not in cond_ids:
                    obj.condominios.set([morador_perfil.condominio])
                if 'email' in changed_data and obj.email and morador_perfil.email != obj.email:
                    morador_perfil.email = obj.email
                    atualizar.append('email')
                if atualizar:
                    morador_perfil.save(update_fields=atualizar)

        elif obj.tipo_usuario == 'porteiro':
            if cond_principal:
                porteiro_perfil = Porteiro.objects.filter(usuario=obj).first()
                if porteiro_perfil is None:
                    Porteiro.objects.create(
                        usuario=obj,
                        condominio=cond_principal,
                        nome=nome_completo,
                    )
                elif porteiro_perfil.condominio_id != cond_principal.id:
                    porteiro_perfil.condominio = cond_principal
                    porteiro_perfil.save(update_fields=['condominio'])

        elif obj.tipo_usuario == 'zelador':
            if cond_principal:
                zelador_perfil = Zelador.objects.filter(usuario=obj).first()
                if zelador_perfil is None:
                    Zelador.objects.create(
                        usuario=obj,
                        condominio=cond_principal,
                        nome=nome_completo,
                    )
                elif zelador_perfil.condominio_id != cond_principal.id:
                    zelador_perfil.condominio = cond_principal
                    zelador_perfil.save(update_fields=['condominio'])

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

    readonly_fields = ('data_criacao', 'codigo_convite', 'link_convite_moradores')

    fieldsets = (

        ('Dados do Condomínio', {
            'fields': ('nome', 'cnpj', 'endereco', 'telefone', 'email', 'ativo', 'data_criacao'),
        }),

        ('Identidade Visual (PWA dos Moradores)', {
            'fields': ('logo',),
        }),

        ('Link de Convite para Moradores', {
            'fields': ('codigo_convite', 'link_convite_moradores'),
        }),

    )

    inlines = [SindicoUserInline, ZeladorUserInline, PorteiroUserInline, MoradorUserInline, DocumentoInline]

    def formfield_for_dbfield(self, db_field, request, **kwargs):

        formfield = super().formfield_for_dbfield(db_field, request, **kwargs)

        formfield = _aplicar_validador_upload_field(db_field, formfield)

        if db_field.name == 'logo' and formfield is not None:

            formfield.help_text = (
                "Opcional. O nome e a logo deste condomínio são usados automaticamente "
                "no app (PWA) dos moradores, no link de cadastro e em documentos oficiais (PNG, JPG ou WebP)."
            )

        return formfield

    def link_convite_moradores(self, obj):

        if not obj or not obj.pk or not getattr(obj, 'codigo_convite', None):

            return format_html(
                '<span style="color:#64748b;font-size:13px;">{}</span>',
                'Salve o condomínio primeiro para gerar o link de convite e habilitar o botão de cópia.',
            )

        caminho = reverse('cadastro_morador', kwargs={'codigo_convite': obj.codigo_convite})

        onclick_js = (
            "(function(btn){"
            "var url=window.location.origin+btn.getAttribute('data-convite-path');"
            "var marcar=function(){btn.textContent='Link copiado!';"
            "setTimeout(function(){btn.textContent='Copiar link';},2000);};"
            "if(navigator.clipboard&&navigator.clipboard.writeText){"
            "navigator.clipboard.writeText(url).then(marcar).catch(function(){"
            "var ta=document.createElement('textarea');ta.value=url;"
            "ta.setAttribute('readonly','');ta.style.position='fixed';ta.style.opacity='0';"
            "document.body.appendChild(ta);ta.select();document.execCommand('copy');"
            "document.body.removeChild(ta);marcar();});"
            "}else{"
            "var ta=document.createElement('textarea');ta.value=url;"
            "ta.setAttribute('readonly','');ta.style.position='fixed';ta.style.opacity='0';"
            "document.body.appendChild(ta);ta.select();document.execCommand('copy');"
            "document.body.removeChild(ta);marcar();}"
            "})(this)"
        )

        return format_html(
            '<div style="display:flex;flex-direction:column;gap:8px;max-width:680px;">'
            '<div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px;">'
            '<code style="padding:6px 10px;border-radius:8px;background:rgba(148,163,184,0.16);'
            'font-size:13px;word-break:break-all;">{}</code>'
            '<button type="button" data-convite-path="{}" onclick="{}" '
            'style="padding:6px 12px;border-radius:8px;border:1px solid #3b82f6;'
            'background:#2563eb;color:#ffffff;font-size:12px;font-weight:600;cursor:pointer;">'
            'Copiar link</button>'
            '</div>'
            '<span style="color:#64748b;font-size:12px;">'
            'Compartilhe este link com os moradores para cadastro e instalação do app do condomínio. '
            'O código de convite é fixo e somente leitura para não invalidar convites já distribuídos.'
            '</span>'
            '</div>',
            caminho,
            caminho,
            onclick_js,
        )

    link_convite_moradores.short_description = 'Link de Cadastro (Moradores)'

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

    list_filter = ('condominio',)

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

        if obj.usuario_id:

            usuario = obj.usuario

            if usuario.tipo_usuario not in ('sindico', 'admin'):

                usuario.tipo_usuario = 'sindico'

                usuario.save(update_fields=['tipo_usuario'])

            if obj.condominio_id:

                usuario.condominios.add(obj.condominio)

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

    def save_model(self, request, obj, form, change):

        super().save_model(request, obj, form, change)

        if obj.usuario_id:

            usuario = obj.usuario

            if usuario.tipo_usuario not in ('zelador', 'admin'):

                usuario.tipo_usuario = 'zelador'

                usuario.save(update_fields=['tipo_usuario'])

            if obj.condominio_id:

                if usuario.tipo_usuario == 'admin':

                    usuario.condominios.add(obj.condominio)

                else:

                    usuario.condominios.set([obj.condominio])

@admin.register(Porteiro)

class PorteiroAdmin(TenantAdminMixin, ModelAdmin):

    list_display = ('nome', 'usuario', 'condominio', 'cargo')

    list_filter = ('condominio', 'cargo')

    search_fields = ('nome', 'usuario__username', 'condominio__nome')

    autocomplete_fields = ('usuario', 'condominio')

    def save_model(self, request, obj, form, change):

        super().save_model(request, obj, form, change)

        if obj.usuario_id:

            usuario = obj.usuario

            if usuario.tipo_usuario not in ('porteiro', 'admin'):

                usuario.tipo_usuario = 'porteiro'

                usuario.save(update_fields=['tipo_usuario'])

            if obj.condominio_id:

                if usuario.tipo_usuario == 'admin':

                    usuario.condominios.add(obj.condominio)

                else:

                    usuario.condominios.set([obj.condominio])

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

        criou_usuario_auto = False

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

            criou_usuario_auto = True

            messages.success(request, f"Conta criada automaticamente: Login = '{username}' | Senha = 'Mudar@123'")

        super().save_model(request, obj, form, change)

        if obj.usuario_id and not criou_usuario_auto:

            usuario = obj.usuario

            eh_sindico_ou_admin = (
                usuario.tipo_usuario in ('sindico', 'admin')
                or Sindico.objects.filter(usuario=usuario).exists()
            )

            campos_atualizar = []

            if not eh_sindico_ou_admin and usuario.tipo_usuario != 'morador':

                usuario.tipo_usuario = 'morador'

                campos_atualizar.append('tipo_usuario')

            if obj.email and usuario.email != obj.email:

                usuario.email = obj.email

                campos_atualizar.append('email')

            if campos_atualizar:

                usuario.save(update_fields=campos_atualizar)

            if obj.condominio_id:

                if eh_sindico_ou_admin:

                    usuario.condominios.add(obj.condominio)

                else:

                    usuario.condominios.set([obj.condominio])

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

