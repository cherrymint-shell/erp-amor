from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('expenses', '0029_saved_views_and_workspace_preferences'),
    ]

    operations = [
        migrations.AddField(
            model_name='category',
            name='needs_review',
            field=models.BooleanField(db_index=True, default=False, verbose_name='Pendiente de revisión humana'),
        ),
        migrations.AddField(
            model_name='expenseimportjob',
            name='report_count',
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='expenseimportjob',
            name='pending_categories',
            field=models.JSONField(blank=True, default=list),
        ),
    ]
