import logging

from celery import shared_task
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from expenses.models import Expense, ExpenseExportJob, ExpenseImportJob
from expenses.services.excel_service import export_expenses_to_excel, import_expenses_from_excel_result

logger = logging.getLogger(__name__)


@shared_task(bind=True, acks_late=True, reject_on_worker_lost=True)
def process_expense_import(self, job_id):
    with transaction.atomic():
        job = ExpenseImportJob.objects.select_for_update().get(pk=job_id)
        if job.status in (ExpenseImportJob.Status.SUCCEEDED, ExpenseImportJob.Status.INVALID):
            return job.status
        if job.status == ExpenseImportJob.Status.FAILED:
            return job.status
        job.status = ExpenseImportJob.Status.RUNNING
        job.save(update_fields=['status', 'updated_at'])

    try:
        with transaction.atomic():
            job = ExpenseImportJob.objects.select_for_update().get(pk=job_id)
            if job.status in (ExpenseImportJob.Status.SUCCEEDED, ExpenseImportJob.Status.INVALID):
                return job.status
            with job.source_file.open('rb') as source_file:
                result = import_expenses_from_excel_result(source_file, job.user)
            job.row_count = result['row_count']
            job.valid_rows = result['valid_rows']
            job.review_rows = result['review_rows']
            job.imported_count = result['imported_count']
            job.report_count = result['report_count']
            job.pending_categories = result['pending_categories']
            job.errors = result['errors']
            job.status = ExpenseImportJob.Status.INVALID if result['errors'] else ExpenseImportJob.Status.SUCCEEDED
            job.completed_at = timezone.now()
            job.save(update_fields=[
                'row_count', 'valid_rows', 'review_rows', 'imported_count', 'report_count', 'pending_categories',
                'errors', 'status', 'completed_at', 'updated_at',
            ])
            return job.status
    except FileNotFoundError:
        logger.exception('Expense import source file is unavailable for job %s', job_id)
        ExpenseImportJob.objects.filter(
            pk=job_id,
            status=ExpenseImportJob.Status.RUNNING,
        ).update(
            status=ExpenseImportJob.Status.FAILED,
            errors=[{
                'row': None,
                'message': 'El archivo de origen ya no está disponible. Vuelve a cargarlo o reintenta cuando el almacenamiento esté conectado.',
            }],
            completed_at=timezone.now(),
        )
        return ExpenseImportJob.Status.FAILED
    except Exception:
        logger.exception('Expense import task failed for job %s', job_id)
        ExpenseImportJob.objects.filter(
            pk=job_id,
            status=ExpenseImportJob.Status.RUNNING,
        ).update(
            status=ExpenseImportJob.Status.FAILED,
            errors=[{
                'row': None,
                'message': f'No se pudo completar la importación #{job_id}. Puedes reintentarla; si vuelve a fallar, informa este número a soporte.',
            }],
            completed_at=timezone.now(),
        )
        return ExpenseImportJob.Status.FAILED


@shared_task(bind=True, acks_late=True, reject_on_worker_lost=True)
def process_expense_export(self, job_id):
    with transaction.atomic():
        job = ExpenseExportJob.objects.select_for_update().get(pk=job_id)
        if job.status in (ExpenseExportJob.Status.SUCCEEDED, ExpenseExportJob.Status.FAILED):
            return job.status
        job.status = ExpenseExportJob.Status.RUNNING
        job.save(update_fields=['status', 'updated_at'])

    try:
        with transaction.atomic():
            job = ExpenseExportJob.objects.select_for_update().get(pk=job_id)
            if job.status in (ExpenseExportJob.Status.SUCCEEDED, ExpenseExportJob.Status.FAILED):
                return job.status
            queryset = Expense.objects.select_related(
                'vendor', 'category', 'project', 'responsible_person', 'report', 'purchase_order',
            ).order_by('-date', '-pk')
            project_id = job.filters.get('project')
            category_id = job.filters.get('category')
            if project_id:
                queryset = queryset.filter(project_id=project_id)
            if category_id:
                queryset = queryset.filter(category_id=category_id)
            content = export_expenses_to_excel(queryset)
            job.result_file.save(
                f'Gastos_{job.pk}.xlsx',
                ContentFile(content),
                save=False,
            )
            job.status = ExpenseExportJob.Status.SUCCEEDED
            job.completed_at = timezone.now()
            job.save(update_fields=['result_file', 'status', 'completed_at', 'updated_at'])
            return job.status
    except Exception:
        logger.exception('Expense export task failed for job %s', job_id)
        ExpenseExportJob.objects.filter(
            pk=job_id,
            status=ExpenseExportJob.Status.RUNNING,
        ).update(
            status=ExpenseExportJob.Status.FAILED,
            error='No se pudo generar la exportación. Contacta a soporte.',
            completed_at=timezone.now(),
        )
        return ExpenseExportJob.Status.FAILED
