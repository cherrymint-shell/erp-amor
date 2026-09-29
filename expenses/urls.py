from django.urls import path
from . import views
from talent.views import taxonomy_dictionary

urlpatterns = [
    path('health/ready/', views.health_readiness, name='health_readiness'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('diccionario/', taxonomy_dictionary, name='taxonomy_dictionary'),
    
    path('', views.dashboard, name='dashboard'),
    path('buscar/', views.global_search, name='global_search'),
    path('preferencias/', views.workspace_preferences, name='workspace_preferences'),
    path('vistas-guardadas/nueva/', views.saved_view_create, name='saved_view_create'),
    path('vistas-guardadas/<int:pk>/predeterminada/', views.saved_view_default, name='saved_view_default'),
    path('vistas-guardadas/<int:pk>/eliminar/', views.saved_view_delete, name='saved_view_delete'),
    path('pendientes/', views.work_inbox, name='work_inbox'),
    path('pendientes/<int:pk>/leer/', views.work_notification_read, name='work_notification_read'),
    path('pendientes/<int:pk>/resolver/', views.work_notification_resolve, name='work_notification_resolve'),
    path('pendientes/leer-todas/', views.work_notifications_read_all, name='work_notifications_read_all'),
    path('pendientes/accion-masiva/', views.work_notifications_bulk, name='work_notifications_bulk'),
    path('api/dashboard/data/', views.dashboard_data, name='dashboard_data'),
    path('gastos/', views.ExpenseListView.as_view(), name='expense_list'),
    path('gastos/nuevo/', views.ExpenseCreateView.as_view(), name='expense_create'),
    path('gastos/<int:pk>/editar/', views.expense_edit, name='expense_edit'),
    path('gastos/<int:pk>/eliminar/', views.expense_delete, name='expense_delete'),
    path('gastos/documento/<int:pk>/eliminar/', views.delete_document, name='delete_document'),
    
    # Rendiciones Agrupadas (Informes de Viaje / Faena)
    path('rendiciones/', views.expense_report_list, name='expense_report_list'),
    path('rendiciones/nueva/', views.expense_report_create, name='expense_report_create'),
    path('rendiciones/<int:pk>/', views.expense_report_detail, name='expense_report_detail'),
    path('rendiciones/<int:pk>/accion/<str:action>/', views.expense_report_action, name='expense_report_action'),
    
    # Flujo de aprobación y Cuentas por Pagar
    path('gastos/cuentas-por-pagar/', views.accounts_payable, name='accounts_payable'),
    path('gastos/<int:pk>/aprobar/<str:action>/', views.approve_expense, name='approve_expense'),
    
    # Export / Import
    path('gastos/exportar/csv/', views.export_expenses_csv, name='export_csv'),
    path('gastos/exportar/transferencias/', views.export_bank_transfer_csv, name='export_bank_transfer_csv'),
    path('exportar-excel/', views.export_expenses_excel, name='export_expenses_excel'),
    path('exportar-excel/trabajo/<int:pk>/', views.expense_export_job_status, name='expense_export_job_status'),
    path('exportar-excel/trabajo/<int:pk>/descargar/', views.expense_export_job_download, name='expense_export_job_download'),
    path('importar-excel/', views.import_expenses_excel, name='import_expenses_excel'),
    path('importar-excel/<int:pk>/', views.expense_import_preview, name='expense_import_preview'),
    path('importar-excel/<int:pk>/confirmar/', views.expense_import_confirm, name='expense_import_confirm'),
    path('importar-excel/<int:pk>/errores/', views.expense_import_error_report, name='expense_import_error_report'),
    path('plantilla-excel/', views.download_excel_template, name='download_excel_template'),
    
    path('f29/simulador/', views.f29_simulator, name='f29_simulator'),
    path('proyectos/', views.project_list, name='project_list'),
    path('proyectos/<int:pk>/', views.project_detail, name='project_detail'),
    path('proyectos/<int:pk>/fase/nueva/', views.project_add_phase, name='project_add_phase'),
    
    path('gestion/', views.gestion_panel, name='gestion_panel'),
    path('gestion/configuracion/', views.settings_edit, name='settings_edit'),
    
    path('gestion/proyectos/nuevo/', views.project_create, name='project_create'),
    path('gestion/proyectos/<int:pk>/editar/', views.project_edit, name='project_edit'),
    path('gestion/proyectos/<int:pk>/eliminar/', views.project_delete, name='project_delete'),
    path('gestion/proyectos/<int:pk>/restaurar/', views.project_restore, name='project_restore'),
    
    path('gestion/categorias/nuevo/', views.category_create, name='category_create'),
    path('gestion/categorias/<int:pk>/editar/', views.category_edit, name='category_edit'),
    path('gestion/categorias/<int:pk>/eliminar/', views.category_delete, name='category_delete'),
    path('gestion/categorias/<int:pk>/restaurar/', views.category_restore, name='category_restore'),
    
    path('gestion/proveedores/nuevo/', views.vendor_create, name='vendor_create'),
    path('gestion/proveedores/<int:pk>/editar/', views.vendor_edit, name='vendor_edit'),
    path('gestion/proveedores/<int:pk>/eliminar/', views.vendor_delete, name='vendor_delete'),
    path('gestion/proveedores/<int:pk>/restaurar/', views.vendor_restore, name='vendor_restore'),
    
    path('gestion/responsables/nuevo/', views.responsable_create, name='responsable_create'),
    path('gestion/responsables/<int:pk>/editar/', views.responsable_edit, name='responsable_edit'),
    path('gestion/responsables/<int:pk>/eliminar/', views.responsable_delete, name='responsable_delete'),
    path('gestion/responsables/<int:pk>/restaurar/', views.responsable_restore, name='responsable_restore'),
    
    # SII AJAX Endpoints
    path('api/sii/validate-rut/', views.api_sii_validate_rut, name='api_sii_validate_rut'),
    path('api/sii/taxpayer-info/', views.api_sii_taxpayer_info, name='api_sii_taxpayer_info'),
    path('api/sii/calculate-taxes/', views.api_sii_calculate_taxes, name='api_sii_calculate_taxes'),
    path('api/proyectos/<int:project_id>/ordenes-compra/', views.project_purchase_orders, name='project_purchase_orders'),
]
