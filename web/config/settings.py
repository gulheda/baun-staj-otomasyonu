import os
import warnings
from pathlib import Path

from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured
from django.core.management.utils import get_random_secret_key

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ.get("SECRET_KEY") or get_random_secret_key()
DEBUG = os.environ.get("DEBUG", "").lower() in {"1", "true", "yes", "on"}
# K-22: canlı web akışında tarama modele gitmez. Eski W-03 testleri bu ayarı
# sahte istemciyle açar.
ON_KONTROL_MODEL = False


def _kimlik_anahtari() -> str:
    anahtar = os.environ.get("TC_KIMLIK_ANAHTARI")
    if not anahtar:
        if not DEBUG:
            raise ImproperlyConfigured("TC_KIMLIK_ANAHTARI ortam değişkeni zorunludur.")
        # Web ve işçi aynı geliştirme veritabanını yeniden başlatınca da okuyabilmeli.
        yol = BASE_DIR / ".env.ek1-dev"
        warnings.warn(
            f"TC_KIMLIK_ANAHTARI eksik, geliştirme anahtarı kullanılıyor ({yol}).",
            RuntimeWarning,
            stacklevel=2,
        )
        try:
            with yol.open("x", encoding="ascii") as dosya:
                os.fchmod(dosya.fileno(), 0o600)
                dosya.write(Fernet.generate_key().decode())
        except FileExistsError:
            pass
        anahtar = yol.read_text(encoding="ascii")
    try:
        Fernet(anahtar)
    except ValueError as hata:
        raise ImproperlyConfigured(
            "TC_KIMLIK_ANAHTARI geçerli bir Fernet anahtarı olmalı."
        ) from hata
    return anahtar


TC_KIMLIK_ANAHTARI = _kimlik_anahtari()
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "simple_history",
    "basvurular.apps.BasvurularConfig",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "simple_history.middleware.HistoryRequestMiddleware",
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
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}
AUTH_USER_MODEL = "basvurular.Kullanici"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{validator}"}
    for validator in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]
LOGIN_URL = "giris"
LOGIN_REDIRECT_URL = "anasayfa"
SIMPLE_HISTORY_REVERT_DISABLED = True
DENETIM_IS_ZAMAN_ASIMI_DAKIKA = int(os.environ.get("DENETIM_IS_ZAMAN_ASIMI_DAKIKA", "15"))

LANGUAGE_CODE = "tr"
TIME_ZONE = "Europe/Istanbul"
USE_TZ = True
STATIC_URL = "static/"
MEDIA_ROOT = BASE_DIR / "medya"
MEDIA_URL = "/medya/"
