"""Django settings for the local ScopeGuard demo."""

import os
from pathlib import Path
from uuid import uuid4

from django.core.exceptions import ImproperlyConfigured


BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY.strip():
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY in the environment.")

DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
ROOT_URLCONF = "config.urls"

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "scopeguard",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
            ],
        },
    },
]

# Independent connections must see the same file during concurrent decision tests.
test_db_dir = Path(os.environ.get("SCOPEGUARD_TEST_DB_DIR") or BASE_DIR)
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        # Take the write lock before reading conditions that a concurrent write can change.
        "OPTIONS": {"transaction_mode": "IMMEDIATE"},
        "NAME": os.environ.get("SCOPEGUARD_DB_PATH") or BASE_DIR / "db.sqlite3",
        "TEST": {"NAME": test_db_dir / f"scopeguard-test-{uuid4().hex}.sqlite3"},
    },
}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PARSER_CLASSES": [
        "scopeguard.parsers.UnicodeJSONParser",
        "rest_framework.parsers.FormParser",
        "rest_framework.parsers.MultiPartParser",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "scopeguard.exceptions.api_exception_handler",
}

LANGUAGE_CODE = "zh-hant"
TIME_ZONE = "Asia/Taipei"
USE_TZ = True
STATIC_URL = "/static/"
LOGIN_REDIRECT_URL = "swagger-ui"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


SWAGGER_UI_DIST = "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.34.1"
SPECTACULAR_SETTINGS = {
    "TITLE": "ScopeGuard API",
    "DESCRIPTION": (
        "建立原始基準、評估需求變更並記錄決策。Swagger 使用 Django 登入工作階段，"
        "會自動帶入寫入所需的 CSRF 權杖。"
        "寫入時傳入未列出的欄位會回 400。受保護的 API 錯誤使用 code、message、fields。"
        "呼叫不支援的方法會回 405。"
    ),
    "VERSION": "1.0.0",
    "COMPONENT_SPLIT_REQUEST": True,
    "SERVE_INCLUDE_SCHEMA": False,
    "SWAGGER_UI_DIST": SWAGGER_UI_DIST,
    "SWAGGER_UI_FAVICON_HREF": f"{SWAGGER_UI_DIST}/favicon-32x32.png",
    "SWAGGER_UI_SETTINGS": {"deepLinking": True, "validatorUrl": None},
}
