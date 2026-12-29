import uuid
from django.db import migrations, models
import django.utils.timezone
import portaria.pwa_sindico


def popular_pwa_tokens(apps, schema_editor):
    CustomUser = apps.get_model('portaria', 'CustomUser')
    for usuario in CustomUser.objects.filter(pwa_token__isnull=True).iterator():
        usuario.pwa_token = uuid.uuid4()
        usuario.save(update_fields=['pwa_token'])


class Migration(migrations.Migration):

    atomic = False

    dependencies = [
        ('portaria', '0032_pauta_abrangencia_pauta_bloco_alvo_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='customuser',
            name='pwa_nome',
            field=models.CharField(
                blank=True,
                help_text='Opcional. Recomendado até 15 caracteres — ex.: Síndico Jonas',
                max_length=40,
                null=True,
                verbose_name='Nome personalizado do PWA',
            ),
        ),
        migrations.AddField(
            model_name='customuser',
            name='pwa_logo',
            field=models.ImageField(
                blank=True,
                help_text='Opcional. PNG, JPG ou WebP (máx. 2 MB). Gera ícones 180x180, 192x192 e 512x512 automaticamente.',
                null=True,
                upload_to=portaria.pwa_sindico.upload_pwa_logo_sindico,
                validators=[portaria.pwa_sindico.validar_logo_pwa_sindico],
                verbose_name='Logotipo personalizado do PWA',
            ),
        ),
        migrations.AddField(
            model_name='customuser',
            name='pwa_updated_at',
            field=models.DateTimeField(
                default=django.utils.timezone.now,
                editable=False,
                verbose_name='Última atualização do PWA',
            ),
        ),
        migrations.AddField(
            model_name='customuser',
            name='pwa_token',
            field=models.UUIDField(
                editable=False,
                null=True,
                verbose_name='Token PWA',
            ),
        ),
        migrations.RunPython(popular_pwa_tokens, reverse_code=migrations.RunPython.noop),
        migrations.AlterField(
            model_name='customuser',
            name='pwa_token',
            field=models.UUIDField(
                default=uuid.uuid4,
                editable=False,
                unique=True,
                verbose_name='Token PWA',
            ),
        ),
    ]
