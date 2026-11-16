from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0006_organization_user_organization'),
    ]

    operations = [
        migrations.AddField(
            model_name='organization',
            name='plan',
            field=models.CharField(
                choices=[
                    ('FREE_20', 'Free (20 seats)'),
                    ('TEAM_50', '50 seats'),
                    ('TEAM_100', '100 seats'),
                    ('UNLIMITED', 'Unlimited seats'),
                ],
                default='FREE_20',
                max_length=12,
            ),
        ),
    ]
