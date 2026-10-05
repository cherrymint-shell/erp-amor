from django.urls import path
from . import views

app_name = 'talent'

urlpatterns = [
    path('', views.candidate_list, name='talent_index'),
    path('especialistas/', views.candidate_list, name='candidate_list'),
    path('diccionario/', views.taxonomy_dictionary, name='taxonomy_dictionary'),
    path('especialistas/nuevo/', views.candidate_create, name='candidate_create'),
    path('especialistas/<int:pk>/', views.candidate_detail, name='candidate_detail'),
    path('especialistas/<int:pk>/editar/', views.candidate_edit, name='candidate_edit'),
    path('especialistas/<int:pk>/pdf/', views.candidate_pdf, name='candidate_pdf'),
    path('especialistas/<int:pk>/estado/', views.candidate_status_override, name='candidate_status_override'),
    
    # Evaluaciones 7D
    path('evaluaciones/nueva/', views.evaluation_create, name='evaluation_create'),
    path('especialistas/<int:candidate_pk>/evaluar/', views.evaluation_create, name='evaluation_for_candidate'),
    path('evaluaciones/<int:pk>/', views.evaluation_detail, name='evaluation_detail'),
]
