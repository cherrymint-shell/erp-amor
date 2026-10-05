from django.db import migrations


def normalize_availability(apps, schema_editor):
    candidate = apps.get_model('talent', 'SpecialistCandidate')
    mapping = {
        'INMEDIATA': 'INMEDIATA_FULL_TIME',
        'DOS_SEMANAS': '15_DIAS_HABILES',
        'UN_MES': '30_DIAS_HABILES',
        'FREELANCE_PROYECTO': 'POR_PROYECTO',
    }
    for old_value, new_value in mapping.items():
        candidate.objects.filter(availability=old_value).update(availability=new_value)


class Migration(migrations.Migration):
    dependencies = [('talent', '0003_specialistcandidate_taxonomy_and_matrix')]
    operations = [migrations.RunPython(normalize_availability, migrations.RunPython.noop)]
