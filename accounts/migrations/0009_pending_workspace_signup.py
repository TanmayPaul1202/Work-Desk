import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0008_organization_workspace_details'),
    ]

    operations = [
        migrations.AddField(
            model_name='user',
            name='supabase_auth_id',
            field=models.UUIDField(blank=True, null=True, unique=True),
        ),
        migrations.CreateModel(
            name='PendingWorkspaceSignup',
            fields=[
                ('id', models.BigAutoField(
                    auto_created=True, primary_key=True, serialize=False,
                    verbose_name='ID',
                )),
                ('token_digest', models.CharField(max_length=64, unique=True)),
                ('organization_name', models.CharField(max_length=120)),
                ('organization_slug', models.SlugField(max_length=60, unique=True)),
                ('organization_type', models.CharField(
                    choices=[
                        ('COMPANY', 'Company'),
                        ('STARTUP', 'Startup'),
                        ('AGENCY', 'Agency'),
                        ('PERSONAL_TEAM', 'Personal Team'),
                        ('OTHER', 'Other'),
                    ],
                    max_length=16,
                )),
                ('team_size', models.CharField(
                    choices=[
                        ('JUST_ME', 'Just Me'),
                        ('2_10', '2-10'),
                        ('11_50', '11-50'),
                        ('51_200', '51-200'),
                        ('200_PLUS', '200+'),
                    ],
                    max_length=10,
                )),
                ('industry', models.CharField(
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
                )),
                ('timezone', models.CharField(max_length=64)),
                ('first_name', models.CharField(max_length=30)),
                ('last_name', models.CharField(max_length=30)),
                ('email', models.EmailField(max_length=254)),
                ('username', models.CharField(blank=True, max_length=150)),
                ('job_title', models.CharField(blank=True, max_length=80)),
                ('legal_acceptance_version', models.CharField(max_length=20)),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('expires_at', models.DateTimeField()),
                ('consumed_at', models.DateTimeField(blank=True, null=True)),
            ],
        ),
        migrations.AddIndex(
            model_name='pendingworkspacesignup',
            index=models.Index(
                fields=['expires_at', 'consumed_at'],
                name='accounts_pe_expires_217c55_idx',
            ),
        ),
    ]
