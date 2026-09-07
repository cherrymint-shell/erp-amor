from django.urls import path
from . import views

app_name = 'payroll'

urlpatterns = [
    path('', views.employee_list, name='payroll_index'),
    path('colaboradores/', views.employee_list, name='employee_list'),
    path('colaboradores/nuevo/', views.employee_create, name='employee_create'),
    path('colaboradores/<int:pk>/editar/', views.employee_edit, name='employee_edit'),
    
    path('liquidaciones/', views.slip_list, name='slip_list'),
    path('liquidaciones/generar/', views.slip_generate, name='slip_generate'),
    path('liquidaciones/<int:pk>/', views.slip_detail, name='slip_detail'),
    path('liquidaciones/<int:pk>/firmar/', views.slip_sign, name='slip_sign'),
    
    path('centralizacion/', views.centralization_view, name='centralization'),
    
    path('exportar/previred/', views.export_previred, name='export_previred'),
    path('exportar/lre/', views.export_lre, name='export_lre'),
    path('exportar/banco/', views.export_bank_txt, name='export_bank_txt'),
]
