import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('shops', '0014_mariadb_branch_names'),
    ]

    operations = [
        migrations.CreateModel(
            name='AssistantPolicy',
            fields=[
                ('shop', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, primary_key=True, related_name='assistant_policy', serialize=False, to='shops.shop')),
                ('enabled', models.BooleanField(default=True)),
                ('daily_limit', models.PositiveIntegerField(default=100, help_text='Questions per shop per local day.')),
                ('usage_date', models.DateField(editable=False, null=True)),
                ('used', models.PositiveIntegerField(default=0, editable=False)),
            ],
            options={
                'verbose_name': 'AI assistant',
                'verbose_name_plural': 'AI assistants',
            },
        ),
    ]
