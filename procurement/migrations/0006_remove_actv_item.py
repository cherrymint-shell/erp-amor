from django.db import migrations

def remove_actv(apps, schema_editor):
    ItemCatalog = apps.get_model('procurement', 'ItemCatalog')
    # Use code or name containing 'actv' (case-insensitive)
    from django.db.models import Q
    items_to_delete = ItemCatalog.objects.filter(Q(code__icontains='actv') | Q(name__icontains='actv'))
    items_to_delete.delete()

def revert_remove(apps, schema_editor):
    pass

class Migration(migrations.Migration):

    dependencies = [
        ('procurement', '0005_historicalpurchaseorder'),
    ]

    operations = [
        migrations.RunPython(remove_actv, revert_remove),
    ]
