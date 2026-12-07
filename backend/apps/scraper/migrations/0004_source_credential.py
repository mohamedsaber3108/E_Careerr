from django.db import migrations, models
import django.db.models.deletion
import encrypted_model_fields.fields
import uuid


class Migration(migrations.Migration):

    dependencies = [
        ('jobs', '0022_company_merged_into'),
        ('scraper', '0003_source_proposal'),
    ]

    operations = [
        migrations.CreateModel(
            name='SourceCredential',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('uuid', models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                ('secret', encrypted_model_fields.fields.EncryptedCharField(max_length=200)),
                ('source', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='credential', to='jobs.source')),
            ],
            options={
                'db_table': 'scraper_source_credential',
            },
        ),
    ]
