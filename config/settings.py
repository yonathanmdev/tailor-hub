"""Tailor Hub runs locally by default, with no internet services."""
import os
import secrets
import warnings
from pathlib import Path

from .edition import CUSTOMER as CUSTOMER_MODE

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR.parent / "data" if CUSTOMER_MODE else BASE_DIR
FINANCE_AI_DIR = DATA_DIR / ".finance-ai"
HOSTED_QWEN = False
DATA_DIR.mkdir(parents=True, exist_ok=True)
SIGNING_KEY_PATH = BASE_DIR / ".licenses" / "signing.pem"

# Each new installation gets a private, persistent signing key.
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    key_file = DATA_DIR / ".secret_key"
    if not key_file.exists():
        key_file.touch(mode=0o600, exist_ok=False)
        key_file.write_text(secrets.token_urlsafe(64), encoding="ascii")
    SECRET_KEY = key_file.read_text(encoding="ascii").strip()

DEBUG = not CUSTOMER_MODE and os.environ.get("DJANGO_DEBUG") == "1"
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "[::1]"]
if os.environ.get("TAILOR_HOST"):
    if os.environ["TAILOR_HOST"] in {"tailorhub.ltbdev.com", "mekes.ltbdev.com"}:
        ALLOWED_HOSTS.extend(["mekes.ltbdev.com", "tailorhub.ltbdev.com"])
    else:
        ALLOWED_HOSTS.append(os.environ["TAILOR_HOST"])

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "shops",
    "django.contrib.admin.apps.SimpleAdminConfig" if CUSTOMER_MODE else "django.contrib.admin",
]

MIDDLEWARE = [
    "config.middleware.canonical_host",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "config.middleware.private_pages",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "config.middleware.ShopLocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Pages require a signed-in account unless explicitly marked as public.
    "config.middleware.AccountLoginMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DATA_DIR / "db.sqlite3",
        "OPTIONS": {"timeout": 10, "transaction_mode": "IMMEDIATE"},
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "shops.User"
AUTHENTICATION_BACKENDS = ["shops.backends.ShopBackend"]
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login"
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_AGE = 60 * 60 * 12
CSRF_COOKIE_HTTPONLY = True
# Browsers share cookies across ports on localhost. Keep the two logins separate.
if CUSTOMER_MODE:
    SESSION_COOKIE_NAME = "tailor_customer_session"
    CSRF_COOKIE_NAME = "tailor_customer_csrf"
    LANGUAGE_COOKIE_NAME = "tailor_customer_language"
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = os.environ.get("DJANGO_HTTPS") == "1"
SECURE_SSL_REDIRECT = SESSION_COOKIE_SECURE

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
        "OPTIONS": {"user_attributes": ["username", "full_name"]},
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

USE_I18N = True
LANGUAGE_CODE = "am"
LANGUAGES = [("am", "አማርኛ"), ("en", "English")]
LANGUAGE_COOKIE_AGE = 365 * 24 * 60 * 60
LANGUAGE_COOKIE_HTTPONLY = True
LANGUAGE_COOKIE_SECURE = SESSION_COOKIE_SECURE
LANGUAGE_COOKIE_SAMESITE = "Lax"
TIME_ZONE = "Africa/Addis_Ababa"
USE_TZ = True
STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
# Serve our bundled files directly even when DEBUG is off.
WHITENOISE_USE_FINDERS = True


def _delivery_settings(path):
    """Read this installation's private file. Never inherit shell delivery credentials."""
    keys = {
        "TAILOR_EMAIL_HOST", "TAILOR_EMAIL_PORT", "TAILOR_EMAIL_SSL",
        "TAILOR_EMAIL_FROM", "TAILOR_EMAIL_USER", "TAILOR_EMAIL_PASSWORD",
        "SMS_API_URL", "SMS_API_KEY",
    }
    values = {}
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        lines = []
    except (OSError, UnicodeError):
        warnings.warn("Cannot read the recovery .env file. Check its permissions and UTF-8 encoding.")
        lines = []
    for line in lines:
        key, separator, value = line.strip().removeprefix("export ").partition("=")
        key = key.strip()
        if not separator or key not in keys:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        values[key] = value
    return values


_delivery = _delivery_settings(DATA_DIR / ".env")
EMAIL_HOST = _delivery.get("TAILOR_EMAIL_HOST", "").strip()
DEFAULT_FROM_EMAIL = _delivery.get("TAILOR_EMAIL_FROM", "").strip()
EMAIL_HOST_USER = _delivery.get("TAILOR_EMAIL_USER", "").strip()
EMAIL_HOST_PASSWORD = _delivery.get("TAILOR_EMAIL_PASSWORD", "")
if EMAIL_HOST.lower().rstrip(".") in ("smtp.gmail.com", "smtp.googlemail.com"):
    EMAIL_HOST_PASSWORD = "".join(EMAIL_HOST_PASSWORD.split())
EMAIL_USE_SSL = _delivery.get("TAILOR_EMAIL_SSL") == "1"
EMAIL_USE_TLS = not EMAIL_USE_SSL
try:
    EMAIL_PORT = int(_delivery.get("TAILOR_EMAIL_PORT", 465 if EMAIL_USE_SSL else 587))
except ValueError:
    EMAIL_PORT = 0  # Disable email without blocking the rest of the app.
EMAIL_TIMEOUT = 20

SMS_API_URL = _delivery.get("SMS_API_URL", "https://smsethiopia.et/api/sms/send").strip()
SMS_API_KEY = _delivery.get("SMS_API_KEY", "").strip()
del _delivery
