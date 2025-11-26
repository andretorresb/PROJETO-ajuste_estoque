# config/settings.py
from pathlib import Path
import os
import sys
from dotenv import load_dotenv

# --- Paths
BASE_DIR = Path(__file__).resolve().parent.parent

# --- .env
load_dotenv(BASE_DIR / '.env')

# Quando empacotado com PyInstaller, os arquivos adicionados via --add-data
# são extraídos em runtime para sys._MEIPASS. Detectamos isso e expomos
# um caminho BUNDLED_DATA para apontar para os templates/static empacotados.
if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    BUNDLED_DATA = Path(sys._MEIPASS)
else:
    BUNDLED_DATA = BASE_DIR

# --- Básico
SECRET_KEY = os.getenv('DJANGO_SECRET_KEY', 'dev-insecure-change-me')
DEBUG = os.getenv('DEBUG', 'True') == 'True'
ALLOWED_HOSTS = [
    "*",
    "localhost",
    "127.0.0.1",
]

# --- Apps
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    'rest_framework',
    'corsheaders',

    'core',
    'estoque',
    'web',
]

# --- Middleware (WhiteNoise para servir arquivos estáticos)
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',  # <- Serve arquivos estáticos
    'corsheaders.middleware.CorsMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.AllowAny",),
}

# Apenas DEV. Em produção restrinja.
CORS_ALLOW_ALL_ORIGINS = True

ROOT_URLCONF = 'config.urls'

# --- Templates: incluí caminhos para dev e para o bundle (sys._MEIPASS)
_templates_candidates = [
    BUNDLED_DATA / "web" / "templates",    # -> quando empacotado
    BASE_DIR / "web" / "templates",        # -> desenvolvimento
    BASE_DIR / "templates",                # -> fallback
]

_TEMPLATES_DIRS = []
for p in _templates_candidates:
    sp = str(p)
    if sp not in _TEMPLATES_DIRS:
        _TEMPLATES_DIRS.append(sp)

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': _TEMPLATES_DIRS,
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# --- DB (dev)
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

# --- Passwords
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# --- I18N
LANGUAGE_CODE = 'pt-br'
TIME_ZONE = 'America/Cuiaba'
USE_I18N = True
USE_TZ = True

# --- Static Files Configuration
STATIC_URL = '/static/'

# Diretório onde collectstatic vai colocar todos os arquivos
STATIC_ROOT = BASE_DIR / 'staticfiles'

# Diretórios onde o Django procura arquivos estáticos durante desenvolvimento
# e onde o collectstatic vai buscar os arquivos
_static_candidates = [
    BUNDLED_DATA / "web" / "static",   # quando empacotado
    BASE_DIR / "web" / "static",       # desenvolvimento
    BASE_DIR / "static",               # fallback
]

STATICFILES_DIRS = []
for p in _static_candidates:
    if p.exists():
        sp = str(p)
        if sp not in STATICFILES_DIRS and sp != str(STATIC_ROOT):
            STATICFILES_DIRS.append(sp)

# WhiteNoise configuration para servir arquivos estáticos em produção
STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'

# Fallback para arquivos estáticos não encontrados (útil durante desenvolvimento)
WHITENOISE_USE_FINDERS = True
WHITENOISE_AUTOREFRESH = DEBUG

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'