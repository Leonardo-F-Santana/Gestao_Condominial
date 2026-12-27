from pathlib import Path

import os

from dotenv import load_dotenv

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / '.env')


def _env_bool(name, default=False):
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in ('true', '1', 'yes', 'on')


def _env_list(name):
    raw = os.getenv(name, '')
    return [item.strip() for item in raw.split(',') if item.strip()]


DEBUG = _env_bool('DEBUG', default=False)

SECRET_KEY = (os.getenv('SECRET_KEY') or '').strip()

if not DEBUG:
    if not SECRET_KEY or SECRET_KEY.startswith('django-insecure-') or len(SECRET_KEY) < 32:
        raise ImproperlyConfigured(
            "SECRET_KEY ausente ou insegura para produção (DEBUG=False). "
            "Defina uma SECRET_KEY forte (mínimo 32 caracteres) no arquivo .env."
        )
elif not SECRET_KEY:
    SECRET_KEY = 'django-insecure-dev-only-local-fallback-nao-usar-em-producao'

VAPID_PUBLIC_KEY = (os.getenv('VAPID_PUBLIC_KEY') or '').strip()

VAPID_PRIVATE_KEY = (os.getenv('VAPID_PRIVATE_KEY') or '').strip()

VAPID_ADMIN_EMAIL = (os.getenv('VAPID_ADMIN_EMAIL') or '').strip()

_allowed_hosts_env = _env_list('ALLOWED_HOSTS')

if not DEBUG:
    ALLOWED_HOSTS = [host for host in _allowed_hosts_env if host != '*']
else:
    ALLOWED_HOSTS = _allowed_hosts_env or ['localhost', '127.0.0.1']

_csrf_origins_env = _env_list('CSRF_TRUSTED_ORIGINS')

if DEBUG:
    CSRF_TRUSTED_ORIGINS = list(dict.fromkeys([
        'http://localhost:8000',
        'http://127.0.0.1:8000',
    ] + _csrf_origins_env))
else:
    CSRF_TRUSTED_ORIGINS = _csrf_origins_env

SESSION_COOKIE_HTTPONLY = True

SESSION_COOKIE_SAMESITE = 'Lax'

CSRF_COOKIE_SAMESITE = 'Lax'

CSRF_COOKIE_HTTPONLY = False

SECURE_CONTENT_TYPE_NOSNIFF = True

SECURE_REFERRER_POLICY = 'same-origin'

X_FRAME_OPTIONS = 'DENY'

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

    SECURE_SSL_REDIRECT = _env_bool('SECURE_SSL_REDIRECT', default=True)

    SESSION_COOKIE_SECURE = True

    CSRF_COOKIE_SECURE = True

    SECURE_HSTS_SECONDS = int(os.getenv('SECURE_HSTS_SECONDS', '3600'))

    SECURE_HSTS_INCLUDE_SUBDOMAINS = _env_bool('SECURE_HSTS_INCLUDE_SUBDOMAINS', default=False)

    SECURE_HSTS_PRELOAD = _env_bool('SECURE_HSTS_PRELOAD', default=False)

INSTALLED_APPS = [

    'unfold',                                         

    'unfold.contrib.filters',                     

    'unfold.contrib.forms',                          

    'unfold.contrib.import_export',                                

    'django.contrib.admin',

    'django.contrib.auth',

    'django.contrib.contenttypes',

    'django.contrib.sessions',

    'django.contrib.messages',

    'django.contrib.staticfiles',

    'import_export',                    

    'portaria',           

]

MIDDLEWARE = [

    'django.middleware.security.SecurityMiddleware',

    'django.contrib.sessions.middleware.SessionMiddleware',

    'django.middleware.common.CommonMiddleware',

    'django.middleware.csrf.CsrfViewMiddleware',

    'django.contrib.auth.middleware.AuthenticationMiddleware',

    'django.contrib.messages.middleware.MessageMiddleware',

    'django.middleware.clickjacking.XFrameOptionsMiddleware',

]

ROOT_URLCONF = 'setup.urls'

TEMPLATES = [

    {

        'BACKEND': 'django.template.backends.django.DjangoTemplates',

        'DIRS': [os.path.join(BASE_DIR, 'portaria', 'templates')],

        'APP_DIRS': True,

        'OPTIONS': {

            'context_processors': [

                'django.template.context_processors.request',

                'django.contrib.auth.context_processors.auth',

                'django.contrib.messages.context_processors.messages',

                'portaria.context_processors.notificacoes',

                'portaria.context_processors.condominio_info',

            ],

        },

    },

]

WSGI_APPLICATION = 'setup.wsgi.application'

if (os.getenv('DB_NAME') or '').strip():
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.getenv('DB_NAME'),
            'USER': os.getenv('DB_USER'),
            'PASSWORD': os.getenv('DB_PASSWORD'),
            'HOST': os.getenv('DB_HOST', 'localhost'),
            'PORT': os.getenv('DB_PORT', '5432'),
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }

AUTH_PASSWORD_VALIDATORS = [

    {

        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',

    },

    {

        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
        'OPTIONS': {
            'min_length': 8,
        }

    },

    {
        'NAME': 'portaria.validators.ComplexPasswordValidator',
    },

    {

        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',

    },

    {

        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',

    },

]

LANGUAGE_CODE = 'pt-br'

TIME_ZONE = 'America/Sao_Paulo'

USE_I18N = True

USE_TZ = True

STATIC_URL = 'static/'

STATIC_ROOT = os.path.join(BASE_DIR, 'staticcollect')

STATICFILES_DIRS = [

    os.path.join(BASE_DIR, 'static'),

]

MEDIA_URL = '/media/'

MEDIA_ROOT = os.path.join(BASE_DIR, 'media')

DATA_UPLOAD_MAX_MEMORY_SIZE = 52428800

FILE_UPLOAD_MAX_MEMORY_SIZE = 52428800

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

AUTH_USER_MODEL = 'portaria.CustomUser'

LOGIN_REDIRECT_URL = 'home'

LOGIN_URL = 'login'

LOGOUT_REDIRECT_URL = 'login'

EMAIL_BACKEND = os.getenv('EMAIL_BACKEND', 'django.core.mail.backends.smtp.EmailBackend')

EMAIL_HOST = os.getenv('EMAIL_HOST', 'smtp.gmail.com')

EMAIL_PORT = int(os.getenv('EMAIL_PORT', '465'))

EMAIL_USE_TLS = _env_bool('EMAIL_USE_TLS', default=False)

EMAIL_USE_SSL = _env_bool('EMAIL_USE_SSL', default=True)

EMAIL_TIMEOUT = 10

EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')

EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')

DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL') or (
    f'Gestão Condominial <{EMAIL_HOST_USER}>' if EMAIL_HOST_USER else 'webmaster@localhost'
)

from django.urls import reverse_lazy

UNFOLD = {

    "SITE_TITLE": "KS TECH - Gestão de Ativos",

    "SITE_HEADER": "KS TECH - Gestão de Ativos",

    "SITE_SUBHEADER": "Painel de Administração SaaS",

    "SITE_URL": "/admin/",

    "SITE_SYMBOL": "apartment",

    "SHOW_HISTORY": True,

    "SHOW_VIEW_ON_SITE": False,

    "SHOW_BACK_BUTTON": True,

    "BORDER_RADIUS": "8px",

    "DASHBOARD_CALLBACK": "portaria.dashboard.dashboard_callback",

    "COLORS": {

        "base": {

            "50": "250 250 252",

            "100": "241 245 249",

            "200": "226 232 240",

            "300": "203 213 225",

            "400": "148 163 184",

            "500": "100 116 139",

            "600": "71 85 105",

            "700": "51 65 85",

            "800": "30 41 59",

            "900": "15 23 42",

            "950": "2 6 23",

        },

        "primary": {

            "50": "239 246 255",

            "100": "219 234 254",

            "200": "191 219 254",

            "300": "147 197 253",

            "400": "96 165 250",

            "500": "59 130 246",

            "600": "37 99 235",

            "700": "29 78 216",

            "800": "30 64 175",

            "900": "30 58 138",

            "950": "23 37 84",

        },

    },

    "SIDEBAR": {

        "show_search": True,

        "show_all_applications": False,

        "navigation": [

            {

                "title": "Painel",

                "separator": True,

                "collapsible": False,

                "items": [

                    {

                        "title": "Dashboard",

                        "icon": "dashboard",

                        "link": reverse_lazy("admin:index"),

                    },

                ],

            },

            {

                "title": "Gestão de Locatários",

                "separator": True,

                "collapsible": False,

                "items": [

                    {

                        "title": "Condomínios",

                        "icon": "apartment",

                        "link": reverse_lazy("admin:portaria_condominio_changelist"),

                    },

                    {

                        "title": "Síndicos",

                        "icon": "admin_panel_settings",

                        "link": reverse_lazy("admin:portaria_sindico_changelist"),

                    },

                    {

                        "title": "Zeladores",

                        "icon": "engineering",

                        "link": reverse_lazy("admin:portaria_zelador_changelist"),

                    },

                    {

                        "title": "Porteiros",

                        "icon": "badge",

                        "link": reverse_lazy("admin:portaria_porteiro_changelist"),

                    },

                    {

                        "title": "Moradores",

                        "icon": "people",

                        "link": reverse_lazy("admin:portaria_morador_changelist"),

                    },

                ],

            },

            {

                "title": "Acesso",

                "separator": True,

                "collapsible": True,

                "items": [

                    {

                        "title": "Usuários",

                        "icon": "person",

                        "link": reverse_lazy("admin:portaria_customuser_changelist"),

                    },

                    {

                        "title": "Grupos",

                        "icon": "group",

                        "link": reverse_lazy("admin:auth_group_changelist"),

                    },

                ],

            },

        ],

    },

}

AUTHENTICATION_BACKENDS = [

    'django.contrib.auth.backends.ModelBackend',

]

