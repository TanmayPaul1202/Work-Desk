from django.db import migrations, models
import django.db.models.deletion


def assign_existing_projects_to_default_organization(apps, schema_editor):
    Project = apps.get_model('tasks', 'Project')
    alias = schema_editor.connection.alias
    Organization = apps.get_model('accounts', 'Organization')
    organization = Organization.objects.using(alias).get(name='WorkDesk')
    Project.objects.using(alias).update(organization_id=organization.pk)


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0006_organization_user_organization'),
        ('tasks', '0004_activity_is_demo_attachment_is_demo_comment_is_demo_and_more'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='project',
            name='unique_project_key',
        ),
        migrations.AddField(
            model_name='project',
            name='organization',
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.CASCADE,
                related_name='projects', to='accounts.organization',
            ),
        ),
        migrations.RunPython(
            assign_existing_projects_to_default_organization,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name='project',
            name='organization',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name='projects', to='accounts.organization',
            ),
        ),
        migrations.AddConstraint(
            model_name='project',
            constraint=models.UniqueConstraint(
                fields=('organization', 'key'),
                name='unique_project_org_key',
            ),
        ),
    ]
