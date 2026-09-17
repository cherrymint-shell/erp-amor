from django.db import migrations

def seed_data(apps, schema_editor):
    Category = apps.get_model('expenses', 'Category')
    Project = apps.get_model('expenses', 'Project')

    # Renumerar categorías de proyectos 1200
    categories_1200 = [
        ("1201", "Ingeniería"),
        ("1202", "Suministros"),
        ("1203", "Construcción / Terreno"),
        ("1204", "Servicios Generales"),
        ("1205", "Asesoría / Consultoría"),
        ("1206", "Innovación y Desarrollo (I+D)"),
        ("1207", "Otros (Proyectos)")
    ]

    parent, _ = Category.objects.get_or_create(code="1200", defaults={"name": "Categorías de Proyectos"})

    for code, name in categories_1200:
        Category.objects.update_or_create(
            code=code,
            defaults={"name": name, "parent": parent}
        )

    # Crear Centro de Costos I+D+i
    idi_cat, _ = Category.objects.get_or_create(
        code="IDI", 
        defaults={"name": "Investigación y Desarrollo", "parent": None}
    )
    
    Project.objects.update_or_create(
        code="IDI-001",
        defaults={
            "name": "Centro de Costos I+D+i",
            "description": "Centro central para agrupar las erogaciones de Innovación, Desarrollo e Investigación.",
            "type": 'COSTO_DIRECTO_PROYECTO',
            "category": idi_cat
        }
    )


def revert_seed(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('expenses', '0015_historicalexpense_historicalproject_and_more'),
    ]

    operations = [
        migrations.RunPython(seed_data, revert_seed),
    ]
