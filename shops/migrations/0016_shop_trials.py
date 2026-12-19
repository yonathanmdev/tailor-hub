from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('shops', '0015_assistant_policy'),
    ]

    operations = [
        migrations.AddField(
            model_name='shop',
            name='is_trial',
            field=models.BooleanField(db_default=False, default=False, verbose_name='Free trial'),
        ),
        migrations.AddField(
            model_name='shop',
            name='upgrade_requested_at',
            field=models.DateTimeField(editable=False, null=True),
        ),
    ]
