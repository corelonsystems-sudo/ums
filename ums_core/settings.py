"""
Django settings for University Management System (UMS).
"""

from pathlib import Path
import os

try:
    from decouple import config, Csv
except ImportError:
    def _parse_bool(value):
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in {'1', 'true', 'yes', 'on'}

    def config(key, default=None, cast=None):
        value = os.environ.get(key, default)
        if cast and value is not None:
            return _parse_bool(value) if cast is bool else cast(value)
        return value

BASE_DIR = Path(__file__).resolve().parent.parent

DEBUG = config('DEBUG', default=False, cast=bool)
SECRET_KEY = config('SECRET_KEY', default='')
if not SECRET_KEY or SECRET_KEY == 'replace-with-generated-secret':
    if DEBUG:
        SECRET_KEY = 'django-insecure-ums-local-development-only'
    else:
        from django.core.exceptions import ImproperlyConfigured
        raise ImproperlyConfigured('Set SECRET_KEY to a unique secret before running with DEBUG=False.')

ALLOWED_HOSTS = [
    host.strip()
    for host in config(
        'ALLOWED_HOSTS',
        default='localhost,127.0.0.1' if DEBUG else '',
    ).split(',')
    if host.strip()
]
if DEBUG:
    # Development server is accessed from varying LAN addresses; accept any host.
    ALLOWED_HOSTS = ['*']

if not DEBUG and not ALLOWED_HOSTS:
    from django.core.exceptions import ImproperlyConfigured
    raise ImproperlyConfigured('Set ALLOWED_HOSTS before running with DEBUG=False.')

# Application definition
INSTALLED_APPS = [
    'jet',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # Third party
    'drf_spectacular',
    'rest_framework',
    'rest_framework_simplejwt',
    'two_factor',
    'django_otp',
    'django_otp.plugins.otp_totp',
    'django_otp.plugins.otp_static',
    'corsheaders',
    'django_filters',
    'crispy_forms',
    'crispy_bootstrap5',
    'import_export',
    # UMS Apps
    'accounts.apps.AccountsConfig',
    'students.apps.StudentsConfig',
    'academics.apps.AcademicsConfig',
    'staff.apps.StaffConfig',
    'finance.apps.FinanceConfig',
    'library.apps.LibraryConfig',
    'hostel.apps.HostelConfig',
    'communications.apps.CommunicationsConfig',
    'reports.apps.ReportsConfig',
    # Core app (provides admin DB tools, app config, and management commands)
    'ums_core.apps.UmsCoreConfig',
]

X_FRAME_OPTIONS = 'SAMEORIGIN'

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django_otp.middleware.OTPMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'accounts.middleware.PrivilegedMFARequiredMiddleware',
    'accounts.middleware.AuditLogMiddleware',
]

ROOT_URLCONF = 'ums_core.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'accounts.context_processors.user_context',
                'accounts.context_processors.admin_dashboard_stats',
            ],
        },
    },
]

WSGI_APPLICATION = 'ums_core.wsgi.application'
ASGI_APPLICATION = 'ums_core.asgi.application'

# Database
DATABASES = {
    'default': {
        'ENGINE': config('DB_ENGINE', default='django.db.backends.sqlite3'),
        'NAME': config('DB_NAME', default=str(BASE_DIR / 'db.sqlite3')),
        'USER': config('DB_USER', default=''),
        'PASSWORD': config('DB_PASSWORD', default=''),
        'HOST': config('DB_HOST', default=''),
        'PORT': config('DB_PORT', default=''),
        'CONN_MAX_AGE': config('DB_CONN_MAX_AGE', default=60, cast=int),
    },
}
if not DEBUG and DATABASES['default']['ENGINE'] == 'django.db.backends.sqlite3':
    from django.core.exceptions import ImproperlyConfigured
    raise ImproperlyConfigured('Production requires PostgreSQL; configure DB_ENGINE and database credentials.')

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Custom User Model
AUTH_USER_MODEL = 'accounts.User'

# Internationalization
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Africa/Nairobi'
USE_I18N = True
USE_TZ = True

# Static files
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'

# Media files
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Default primary key field type
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Crispy Forms
CRISPY_ALLOWED_TEMPLATE_PACKS = "bootstrap5"
CRISPY_TEMPLATE_PACK = "bootstrap5"

# Login URLs
LOGIN_URL = 'two_factor:login'
LOGIN_REDIRECT_URL = 'accounts:dashboard'
LOGOUT_REDIRECT_URL = 'accounts:login'

# REST Framework
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
        'rest_framework.authentication.SessionAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_FILTER_BACKENDS': (
        'django_filters.rest_framework.DjangoFilterBackend',
        'rest_framework.filters.SearchFilter',
        'rest_framework.filters.OrderingFilter',
    ),
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 20,
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
}

# JWT Settings
from datetime import timedelta
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(hours=1),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=1),
    'ROTATE_REFRESH_TOKENS': True,
}
MFA_REQUIRED_ROLES = tuple(
    role.strip()
    for role in config('MFA_REQUIRED_ROLES', default='admin,registrar,finance').split(',')
    if role.strip()
)
TWO_FACTOR_LOGIN_TIMEOUT = 600
TWO_FACTOR_REMEMBER_COOKIE_SECURE = not DEBUG
TWO_FACTOR_REMEMBER_COOKIE_HTTPONLY = True
TWO_FACTOR_REMEMBER_COOKIE_SAMESITE = 'Lax'

# CORS
CORS_ALLOW_ALL_ORIGINS = DEBUG
CORS_ALLOWED_ORIGINS = config(
    'CORS_ALLOWED_ORIGINS',
    default='http://localhost:3000,http://127.0.0.1:3000' if DEBUG else '',
    cast=Csv(),
)

# Email
EMAIL_BACKEND = config(
    'EMAIL_BACKEND',
    default='django.core.mail.backends.console.EmailBackend' if DEBUG else 'django.core.mail.backends.smtp.EmailBackend',
)
EMAIL_HOST = config('EMAIL_HOST', default='')
EMAIL_PORT = config('EMAIL_PORT', default=587, cast=int)
EMAIL_HOST_USER = config('EMAIL_HOST_USER', default='')
EMAIL_HOST_PASSWORD = config('EMAIL_HOST_PASSWORD', default='')
EMAIL_USE_TLS = config('EMAIL_USE_TLS', default=not DEBUG, cast=bool)
DEFAULT_FROM_EMAIL = config('DEFAULT_FROM_EMAIL', default='ums@localhost' if DEBUG else '')
AUDIT_TRUSTED_PROXIES = config('AUDIT_TRUSTED_PROXIES', default='', cast=Csv())

# Celery Configuration
CELERY_BROKER_URL = config('CELERY_BROKER_URL', default='redis://localhost:6379/0')
CELERY_RESULT_BACKEND = config('CELERY_RESULT_BACKEND', default='redis://localhost:6379/0')
SMS_PROVIDER = config('SMS_PROVIDER', default='')
TWILIO_ACCOUNT_SID = config('TWILIO_ACCOUNT_SID', default='')
TWILIO_AUTH_TOKEN = config('TWILIO_AUTH_TOKEN', default='')
TWILIO_FROM_NUMBER = config('TWILIO_FROM_NUMBER', default='')

# Spectacular (Swagger/OpenAPI)
SPECTACULAR_SETTINGS = {
    'TITLE': 'University Management System API',
    'DESCRIPTION': 'REST API for UMS — students, academics, finance, staff, library, hostel, communications.',
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'CONTACT': {'name': 'UMS Admin'},
    'LICENSE': {'name': 'Private'},
}

# Logging
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{levelname} {asctime} {module} {process:d} {thread:d} {message}',
            'style': '{',
        },
        'simple': {'format': '{levelname} {asctime} {message}', 'style': '{'},
    },
    'handlers': {
        'file': {
            'level': 'WARNING',
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': BASE_DIR / 'logs' / 'ums.log',
            'maxBytes': 1024 * 1024 * 5,
            'backupCount': 5,
            'formatter': 'verbose',
        },
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'simple',
        },
    },
    'loggers': {
        'django': {'handlers': ['console', 'file'], 'level': 'WARNING', 'propagate': True},
        'academics': {'handlers': ['console', 'file'], 'level': 'INFO', 'propagate': False},
        'students': {'handlers': ['console', 'file'], 'level': 'INFO', 'propagate': False},
        'finance': {'handlers': ['console', 'file'], 'level': 'INFO', 'propagate': False},
    },
}

# Academic Settings
ACADEMIC_YEAR_START_MONTH = 9  # September
SEMESTERS_PER_YEAR = 2
MAX_CREDITS_PER_SEMESTER = 24
GPA_SCALE = 5.0

# Security headers
SECURE_CROSS_ORIGIN_OPENER_POLICY = None
SECURE_SSL_REDIRECT = config('SECURE_SSL_REDIRECT', default=not DEBUG, cast=bool)
SESSION_COOKIE_SECURE = config('SESSION_COOKIE_SECURE', default=not DEBUG, cast=bool)
CSRF_COOKIE_SECURE = config('CSRF_COOKIE_SECURE', default=not DEBUG, cast=bool)
SECURE_HSTS_SECONDS = config('SECURE_HSTS_SECONDS', default=31536000 if not DEBUG else 0, cast=int)
SECURE_HSTS_INCLUDE_SUBDOMAINS = not DEBUG
SECURE_HSTS_PRELOAD = not DEBUG
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

# Django Jet Reboot Configuration
JET_DEFAULT_THEME = 'default'
JET_SIDE_MENU_COMPACT = True
JET_CHANGE_FORM_SIBLING_LINKS = False
JET_CUSTOM_CSS = 'admin/custom_admin.css'

JET_THEMES = [
    {'theme': 'default', 'color': '#1e3a5f', 'title': 'Indigo (Default)'},
    {'theme': 'green', 'color': '#5cb85c', 'title': 'Green'},
    {'theme': 'light-green', 'color': '#8bc34a', 'title': 'Light Green'},
    {'theme': 'light-blue', 'color': '#5dade2', 'title': 'Light Blue'},
    {'theme': 'light-gray', 'color': '#95a5a6', 'title': 'Light Gray'},
    {'theme': 'light-violet', 'color': '#9b59b6', 'title': 'Light Violet'},
]

JET_SIDE_MENU_ITEMS = [
    {'label': 'Dashboard', 'items': [
        {'label': 'Home', 'url': '/admin/', 'url_blank': False},
        {'label': 'Main Dashboard', 'url': '/dashboard/', 'url_blank': False},
    ]},
    {'label': 'Academics', 'items': [
        {'label': 'Courses', 'url': '/admin/academics/course/', 'url_blank': False},
        {'label': 'Departments', 'url': '/admin/academics/department/', 'url_blank': False},
        {'label': 'Course Allocations', 'url': '/admin/academics/courseallocation/', 'url_blank': False},
        {'label': 'Results', 'url': '/admin/academics/result/', 'url_blank': False},
        {'label': 'Attendance', 'url': '/admin/academics/attendance/', 'url_blank': False},
        {'label': 'Timetable', 'url': '/admin/academics/timetable/', 'url_blank': False},
    ]},
    {'label': 'Students', 'items': [
        {'label': 'Students', 'url': '/admin/students/student/', 'url_blank': False},
        {'label': 'Admissions', 'url': '/admin/students/admission/', 'url_blank': False},
        {'label': 'Course Registrations', 'url': '/admin/students/courseregistration/', 'url_blank': False},
    ]},
    {'label': 'Staff', 'items': [
        {'label': 'Staff Members', 'url': '/admin/staff/staff/', 'url_blank': False},
        {'label': 'Departments', 'url': '/admin/staff/department/', 'url_blank': False},
    ]},
    {'label': 'Finance', 'items': [
        {'label': 'Invoices', 'url': '/admin/finance/invoice/', 'url_blank': False},
        {'label': 'Payments', 'url': '/admin/finance/payment/', 'url_blank': False},
        {'label': 'Fee Structure', 'url': '/admin/finance/feestructure/', 'url_blank': False},
    ]},
    {'label': 'Library', 'items': [
        {'label': 'Books', 'url': '/admin/library/book/', 'url_blank': False},
        {'label': 'Categories', 'url': '/admin/library/category/', 'url_blank': False},
        {'label': 'Borrowings', 'url': '/admin/library/borrowing/', 'url_blank': False},
        {'label': 'Fines', 'url': '/admin/library/fine/', 'url_blank': False},
    ]},
    {'label': 'Hostel', 'items': [
        {'label': 'Hostels', 'url': '/admin/hostel/hostel/', 'url_blank': False},
        {'label': 'Rooms', 'url': '/admin/hostel/room/', 'url_blank': False},
        {'label': 'Allocations', 'url': '/admin/hostel/roomallocation/', 'url_blank': False},
        {'label': 'Maintenance', 'url': '/admin/hostel/maintenance/', 'url_blank': False},
    ]},
    {'label': 'Communications', 'items': [
        {'label': 'Announcements', 'url': '/admin/communications/announcement/', 'url_blank': False},
        {'label': 'Messages', 'url': '/admin/communications/message/', 'url_blank': False},
        {'label': 'Notifications', 'url': '/admin/communications/notification/', 'url_blank': False},
    ]},
    {'label': 'System', 'items': [
        {'label': 'Users', 'url': '/admin/accounts/user/', 'url_blank': False},
        {'label': 'Groups', 'url': '/admin/auth/group/', 'url_blank': False},
    ]},
]
