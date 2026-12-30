import os
import warnings
from pathlib import Path

from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured
from django.core.management.utils import get_random_secret_key

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ.get("SECRET_KEY") or get_random_secret_key()
DEBUG = os.environ.get("DEBUG", "").lower() in {"1", "true", "yes", "on"}
# K-26: tanıtımda öğrenci şifresiz, yalnız numarayla girer. Canlıda açılmaz.
DEMO_GIRIS = os.environ.get("DEMO_GIRIS", "").lower() in {"1", "true", "yes", "on"}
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


TC_KIMLIK_KEY = _kimlik_anahtari()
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
                "basvurular.views.tanitim_modu",
                "basvurular.bot.bekleyen_soru_sayisi",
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
BOT_BILGI_DOSYALARI = tuple(
    Path(yol) for yol in os.environ.get("BOT_BILGI_DOSYALARI", "").split(os.pathsep) if yol
) or (
    BASE_DIR.parent / "docs/kurallar/ek1_denetim_kurallari.md",
    BASE_DIR.parent / "docs/kurallar/diger_belgeler_analizi.md",
    BASE_DIR / "bilgi",
)
BOT_DIZIN_YOLU = Path(os.environ.get("BOT_DIZIN_YOLU", BASE_DIR / "bot_dizini.sqlite3"))
BOT_ZAMAN_ASIMI = float(os.environ.get("BOT_ZAMAN_ASIMI", "30"))
DENETIM_IS_ZAMAN_ASIMI_DAKIKA = int(os.environ.get("DENETIM_IS_ZAMAN_ASIMI_DAKIKA", "15"))
DEFTER_AZAMI_SAYFA = int(os.environ.get("DEFTER_AZAMI_SAYFA", "200"))
# Her sayfa için kutu ve not, ayrıca CSRF, belge ve işlem alanları.
DATA_UPLOAD_MAX_NUMBER_FIELDS = max(1000, 2 * DEFTER_AZAMI_SAYFA + 3)
SITE_URL = os.environ.get("SITE_URL", "http://localhost:8000")
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "")
BURO_EPOSTA = os.environ.get("BURO_EPOSTA", "").strip()
BURO_IZINLI_ALAN_ADI = os.environ.get("BURO_IZINLI_ALAN_ADI", "balikesir.edu.tr").strip()
_DOSYA_EPOSTA = "django.core.mail.backends.filebased.EmailBackend"
_SMTP_EPOSTA = "django.core.mail.backends.smtp.EmailBackend"
_eposta_backendi = os.environ.get(
    "EMAIL_BACKEND",
    _DOSYA_EPOSTA if DEBUG else _SMTP_EPOSTA,
)
_eposta_zaman_asimi = int(os.environ.get("EMAIL_TIMEOUT", "30"))
BILDIRIM_IS_ZAMAN_ASIMI_SANIYE = max(300, 4 * _eposta_zaman_asimi)
_eposta_secenekleri: dict[str, object] = {}
if _eposta_backendi == _DOSYA_EPOSTA:
    _eposta_secenekleri = {"file_path": BASE_DIR / "epostalar"}
elif _eposta_backendi == _SMTP_EPOSTA:
    _smtp_port = os.environ.get("EMAIL_PORT")
    _eposta_secenekleri = {
        "host": os.environ.get("EMAIL_HOST"),
        "port": int(_smtp_port) if _smtp_port else None,
        "username": os.environ.get("EMAIL_HOST_USER"),
        "password": os.environ.get("EMAIL_HOST_PASSWORD"),
        "use_tls": os.environ.get("EMAIL_USE_TLS", "").lower() in {"1", "true", "yes", "on"},
        "use_ssl": os.environ.get("EMAIL_USE_SSL", "").lower() in {"1", "true", "yes", "on"},
        "timeout": _eposta_zaman_asimi,
    }
MAILERS = {"default": {"BACKEND": _eposta_backendi, "OPTIONS": _eposta_secenekleri}}

LANGUAGE_CODE = "tr"
TIME_ZONE = "Europe/Istanbul"
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "statik"
# Dosya değişince adres de değişsin: yayında özetli ad (collectstatic gerekir), geliştirmede ?v=.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "config.statik.SurumluStatik"
        if DEBUG
        else "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"
    },
}
MEDIA_ROOT = BASE_DIR / "medya"
MEDIA_URL = "/medya/"
