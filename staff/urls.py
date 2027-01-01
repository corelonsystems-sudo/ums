from django.urls import path
from . import views

app_name = 'staff'

urlpatterns = [
    path('', views.staff_list, name='staff_list'),
    path('<int:pk>/', views.staff_detail, name='staff_detail'),
    path('<int:pk>/id-card/', views.staff_id_card, name='staff_id_card'),
    path('my-courses/', views.my_courses, name='my_courses'),
    path('my-payroll/', views.my_payroll, name='my_payroll'),
    path('my-leave/', views.my_leave, name='my_leave'),
    path('workload/', views.workload_overview, name='workload_overview'),
    path('create/ajax/', views.staff_create_ajax, name='staff_create_ajax'),
]
