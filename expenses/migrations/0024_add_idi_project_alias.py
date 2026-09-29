from django.db import migrations


def add_idi_project_alias(apps, schema_editor):
    Category = apps.get_model('expenses', 'Category')
    Project = apps.get_model('expenses', 'Project')
    ProjectAlias = apps.get_model('expenses', 'ProjectAlias')
    category, _ = Category.objects.get_or_create(
        code='IDI',
        defaults={'name': 'Investigación y Desarrollo'},
    )
    project, _ = Project.objects.get_or_create(
        code='IDI-001',
        defaults={
            'name': 'Centro de Costos I+D+i',
            'description': 'Centro central para agrupar las erogaciones de Innovación, Desarrollo e Investigación.',
            'type': 'COSTO_DIRECTO_PROYECTO',
            'category_id': category.pk,
        },
    )

    alias = ProjectAlias.objects.filter(value__iexact='Área I+D+i').first()
    if alias and alias.project_id != project.pk:
        raise RuntimeError("El alias 'Área I+D+i' ya está asignado a otro proyecto.")
    if alias is None:
        ProjectAlias.objects.create(project_id=project.pk, value='Área I+D+i')


class Migration(migrations.Migration):
    dependencies = [
        ('expenses', '0023_split_storage_local_for_excel'),
    ]

    operations = [
        migrations.RunPython(add_idi_project_alias, migrations.RunPython.noop),
    ]