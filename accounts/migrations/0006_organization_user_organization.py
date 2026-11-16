from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


def assign_existing_users_to_default_organization(apps, schema_editor):
    Organization = apps.get_model('accounts', 'Organization')
    User = apps.get_model('accounts', 'User')
    organization, _ = Organization.objects.using(schema_editor.connection.alias).get_or_create(
        name='WorkDesk',
    )
    User.objects.using(schema_editor.connection.alias).filter(
        organization__isnull=True,
    ).update(organization_id=organization.pk)


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0005_ratelimitattempt'),
    ]

    operations = [
        migrations.CreateModel(
            name='Organization',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=120)),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now)),
            ],
            options={
                'ordering': ['name', 'pk'],
            },
        ),
        migrations.AddField(
            model_name='user',
            name='organization',
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name='users', to='accounts.organization',
            ),
        ),
        migrations.RunPython(
            assign_existing_users_to_default_organization,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name='user',
            name='organization',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name='users', to='accounts.organization',
            ),
        ),
    ]
