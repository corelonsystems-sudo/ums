from django.urls import path
from django.contrib.auth import views as auth_views
from django.urls import reverse_lazy
from . import views

app_name = 'accounts'

urlpatterns = [
    path('', views.dashboard_view, name='dashboard'),
    path('login/', views.login_view, name='login'),
    path(
        'password-reset/',
        auth_views.PasswordResetView.as_view(
            template_name='accounts/password_reset_form.html',
            email_template_name='accounts/password_reset_email.txt',
            subject_template_name='accounts/password_reset_subject.txt',
            success_url=reverse_lazy('accounts:password_reset_done'),
        ),
        name='password_reset',
    ),
    path(
        'password-reset/done/',
        auth_views.PasswordResetDoneView.as_view(
            template_name='accounts/password_reset_done.html',
        ),
        name='password_reset_done',
    ),
    path(
        'password-reset/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(
            template_name='accounts/password_reset_confirm.html',
            success_url=reverse_lazy('accounts:password_reset_complete'),
        ),
        name='password_reset_confirm',
    ),
    path(
        'password-reset/complete/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='accounts/password_reset_complete.html',
        ),
        name='password_reset_complete',
    ),
    path('logout/', views.logout_view, name='logout'),
    path('profile/', views.profile_view, name='profile'),
    path('users/', views.user_list_view, name='user_list'),
    path('users/register/', views.register_user_view, name='register_user'),
    path('quick-create/<str:action>/', views.quick_create_view, name='quick_create'),
    path('quick-edit/<str:action>/<int:pk>/', views.quick_edit_view, name='quick_edit'),
    path('quick-delete/<str:action>/<int:pk>/', views.quick_delete_view, name='quick_delete'),
    path('users/<int:pk>/reset-password/', views.reset_user_password, name='reset_user_password'),
    path('audit-log/', views.audit_log_view, name='audit_log'),
    path('db-management/', views.db_management_view, name='db_management'),
    path('api/db/export/', views.export_database_api, name='export_db'),
    path('api/db/import/', views.import_database_api, name='import_db'),
]
