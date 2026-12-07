from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('payments', '0013_refund_provider_refund_id'),
    ]

    operations = [
        migrations.AddField(
            model_name='coupon',
            name='batch',
            field=models.CharField(blank=True, db_index=True, default='', help_text='Set on batch-generated codes', max_length=40),
            preserve_default=False,
        ),
    ]
