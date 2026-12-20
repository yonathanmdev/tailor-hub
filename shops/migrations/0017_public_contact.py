import django.core.validators
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('shops', '0016_shop_trials'),
    ]

    operations = [
        migrations.CreateModel(
            name='PublicContact',
            fields=[
                ('id', models.UUIDField(default=uuid.UUID('ad68e511-ca0f-4b0a-8f50-7ccac713ab30'), editable=False, primary_key=True, serialize=False)),
                ('phone', models.CharField(blank=True, max_length=24, validators=[django.core.validators.RegexValidator('^\\+?[0-9][0-9 ()-]{5,22}[0-9]$', 'Enter a phone number, for example 0911 234 567.')])),
                ('telegram', models.CharField(blank=True, max_length=33, validators=[django.core.validators.RegexValidator('\\A@?[A-Za-z][A-Za-z0-9_]{0,31}\\Z', 'Enter just the Telegram username, with or without @.')], verbose_name='Telegram username')),
                ('whatsapp', models.CharField(blank=True, max_length=24, validators=[django.core.validators.RegexValidator('^\\+?[0-9][0-9 ()-]{5,22}[0-9]$', 'Enter a phone number, for example 0911 234 567.')], verbose_name='WhatsApp number')),
                ('email', models.EmailField(blank=True, max_length=254, validators=[django.core.validators.RegexValidator('\\A[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,63}\\Z', 'Enter a public email address, for example support@example.com.')])),
            ],
            options={
                'constraints': [models.CheckConstraint(condition=models.Q(('id', uuid.UUID('ad68e511-ca0f-4b0a-8f50-7ccac713ab30'))), name='single_public_contact')],
            },
        ),
    ]
