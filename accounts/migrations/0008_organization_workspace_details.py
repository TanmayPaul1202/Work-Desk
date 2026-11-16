from django.db import migrations, models
from django.utils.text import slugify


def populate_workspace_slugs(apps, schema_editor):
    Organization = apps.get_model('accounts', 'Organization')
    alias = schema_editor.connection.alias
    organizations = Organization.objects.using(alias).filter(slug__isnull=True).order_by('pk')
    for organization in organizations.iterator():
        base = slugify(organization.name)[:60].strip('-') or f'workspace-{organization.pk}'
        candidate = base
        suffix = 2
        while Organization.objects.using(alias).filter(slug=candidate).exclude(
            pk=organization.pk,
        ).exists():
            tail = f'-{suffix}'
            candidate = f'{base[:60 - len(tail)].rstrip("-")}{tail}'
            suffix += 1
        organization.slug = candidate
        organization.save(update_fields=['slug'])


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0007_organization_plan'),
    ]

    operations = [
        migrations.AddField(
            model_name='organization',
            name='slug',
            field=models.SlugField(blank=True, db_index=False, max_length=60, null=True),
        ),
        migrations.AddField(
            model_name='organization',
            name='organization_type',
            field=models.CharField(
                choices=[
                    ('COMPANY', 'Company'),
                    ('STARTUP', 'Startup'),
                    ('AGENCY', 'Agency'),
                    ('PERSONAL_TEAM', 'Personal Team'),
                    ('OTHER', 'Other'),
                ],
                default='OTHER',
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name='organization',
            name='team_size',
            field=models.CharField(
                choices=[
                    ('JUST_ME', 'Just Me'),
                    ('2_10', '2-10'),
                    ('11_50', '11-50'),
                    ('51_200', '51-200'),
                    ('200_PLUS', '200+'),
                ],
                default='JUST_ME',
                max_length=10,
            ),
        ),
        migrations.AddField(
            model_name='organization',
            name='industry',
            field=models.CharField(
                blank=True,
                choices=[
                    ('IT', 'IT'),
                    ('EDUCATION', 'Education'),
                    ('MARKETING', 'Marketing'),
                    ('FINANCE', 'Finance'),
                    ('HEALTHCARE', 'Healthcare'),
                    ('MANUFACTURING', 'Manufacturing'),
                    ('OTHER', 'Other'),
                ],
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name='organization',
            name='timezone',
            field=models.CharField(default='UTC', max_length=64),
        ),
        migrations.RunPython(populate_workspace_slugs, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='organization',
            name='slug',
            field=models.SlugField(max_length=60, unique=True),
        ),
    ]
