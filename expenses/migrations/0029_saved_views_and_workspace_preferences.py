from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ('expenses', '0028_category_is_active_expense_archived_at_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='SavedView',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('module', models.CharField(choices=[('finance', 'Finanzas y proyectos'), ('procurement', 'Compras'), ('payroll', 'Remuneraciones'), ('talent', 'Talento'), ('admin', 'Administración')], db_index=True, max_length=20)),
                ('route_name', models.CharField(max_length=100)),
                ('name', models.CharField(max_length=80)),
                ('query_params', models.JSONField(blank=True, default=dict)),
                ('is_default', models.BooleanField(default=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='saved_views', to=settings.AUTH_USER_MODEL)),
            ],
            options={'ordering': ['module', 'name']},
        ),
        migrations.AddConstraint(
            model_name='savedview',
            constraint=models.UniqueConstraint(fields=('owner', 'module', 'name'), name='unique_saved_view_name'),
        ),
        migrations.CreateModel(
            name='WorkspacePreference',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('density', models.CharField(choices=[('compact', 'Compacta'), ('comfortable', 'Cómoda')], default='compact', max_length=20)),
                ('start_module', models.CharField(blank=True, choices=[('finance', 'Finanzas y proyectos'), ('procurement', 'Compras'), ('payroll', 'Remuneraciones'), ('talent', 'Talento'), ('admin', 'Administración')], default='', max_length=20)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('default_saved_view', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='expenses.savedview')),
                ('user', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='workspace_preference', to=settings.AUTH_USER_MODEL)),
            ],
            options={'verbose_name': 'Preferencia del espacio de trabajo', 'verbose_name_plural': 'Preferencias del espacio de trabajo'},
        ),
    ]
