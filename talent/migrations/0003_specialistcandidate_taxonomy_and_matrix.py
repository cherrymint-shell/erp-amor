from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('talent', '0002_alter_evaluationrubric7d_candidate'),
    ]

    operations = [
        migrations.AddField(
            model_name='specialistcandidate',
            name='region',
            field=models.CharField(blank=True, max_length=100, null=True, verbose_name='Región'),
        ),
        migrations.AddField(
            model_name='specialistcandidate',
            name='subcategory_title',
            field=models.CharField(blank=True, max_length=150, null=True, verbose_name='Subcategoría Técnica'),
        ),
        migrations.AddField(
            model_name='specialistcandidate',
            name='audited_evidence',
            field=models.JSONField(blank=True, default=dict, verbose_name='Evidencia Técnica Auditada'),
        ),
        migrations.AddField(
            model_name='specialistcandidate',
            name='technical_skills_matrix',
            field=models.JSONField(blank=True, default=list, verbose_name='Matriz de Dominio Técnico'),
        ),
        migrations.AlterField(
            model_name='specialistcandidate',
            name='city',
            field=models.CharField(blank=True, default='Santiago', max_length=100, null=True, verbose_name='Comuna / Ciudad'),
        ),
        migrations.AlterField(
            model_name='specialistcandidate',
            name='category_code',
            field=models.CharField(
                choices=[
                    ('1', '1. Electricidad de Potencia e Infraestructura'),
                    ('2', '2. Automatización y Control Industrial'),
                    ('3', '3. Domótica e Inmótica (BMS & Climatización)'),
                    ('4', '4. Electrónica y Hardware (PCB / Firmware)'),
                    ('5', '5. Redes, Conectividad e Informática (TI & Ciberseguridad)'),
                    ('6', '6. Tecnologías Inmersivas y Gemelos Digitales (VR/AR/LiDAR)'),
                    ('7', '7. Software, Datos, IA y Cloud'),
                    ('8', '8. Gestión de Proyectos y Dirección Técnica (PMO)'),
                    ('9', '9. Administración, Finanzas y Gestión Comercial'),
                ],
                max_length=10,
                verbose_name='Partida / Categoría Principal (1 a 9)',
            ),
        ),
        migrations.AlterField(
            model_name='specialistcandidate',
            name='specialty_title',
            field=models.CharField(max_length=200, verbose_name='Especialidad Técnica Específica'),
        ),
        migrations.AlterField(
            model_name='specialistcandidate',
            name='hourly_rate_clp',
            field=models.DecimalField(blank=True, decimal_places=2, default=None, max_digits=10, null=True, verbose_name='Tarifa por Hora Pactada (CLP)'),
        ),
        migrations.AlterField(
            model_name='specialistcandidate',
            name='monthly_salary_target_clp',
            field=models.DecimalField(blank=True, decimal_places=2, default=None, max_digits=12, null=True, verbose_name='Pretensión de Renta Mensual (CLP)'),
        ),
        migrations.AlterField(
            model_name='specialistcandidate',
            name='availability',
            field=models.CharField(
                choices=[
                    ('INMEDIATA_FULL_TIME', 'Inmediata full time'),
                    ('INMEDIATA_PART_TIME', 'Inmediata Part-Time'),
                    ('15_DIAS_HABILES', '15 días hábiles'),
                    ('30_DIAS_HABILES', '30 días hábiles'),
                    ('POR_PROYECTO', 'Por proyecto'),
                    ('INMEDIATA', 'Inmediata full time (legacy)'),
                    ('DOS_SEMANAS', '2 Semanas (Plazo Aviso)'),
                    ('UN_MES', '1 Mes'),
                    ('FREELANCE_PROYECTO', 'Por Horas / Proyectos Específicos'),
                ],
                default='INMEDIATA_FULL_TIME',
                max_length=30,
                verbose_name='Disponibilidad',
            ),
        ),
    ]
