import os
import warnings
from importlib.util import find_spec
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured
from django.core.management.utils import get_random_secret_key
from django.utils.csp import CSP

BASE_DIR = Path(__file__).resolve().parent.parent
DEBUG = os.environ.get("DEBUG", "").lower() in {"1", "true", "yes", "on"}
# Üretimde her açılışta yeni anahtar oturumları düşürür; anahtar ortamdan gelmeli.
SECRET_KEY = os.environ.get("SECRET_KEY") or (get_random_secret_key() if DEBUG else "")
if not SECRET_KEY:
    raise ImproperlyConfigured("SECRET_KEY ortam değişkeni zorunludur.")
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


def _liste(ad: str, varsayilan: str = "") -> list[str]:
    return [oge.strip() for oge in os.environ.get(ad, varsayilan).split(",") if oge.strip()]


ALLOWED_HOSTS = _liste("ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]")
CSRF_TRUSTED_ORIGINS = _liste("CSRF_TRUSTED_ORIGINS")

if not DEBUG:
    # Tek anahtar: HTTPS kapalıysa Secure çerez tarayıcıda saklanmaz, her giriş CSRF 403 olur.
    _HTTPS = os.environ.get("SECURE_SSL_REDIRECT", "1").lower() in {"1", "true", "yes", "on"}
    SECURE_SSL_REDIRECT = SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = _HTTPS
    SECURE_HSTS_SECONDS = int(os.environ.get("SECURE_HSTS_SECONDS", "31536000")) if _HTTPS else 0
    SECURE_HSTS_INCLUDE_SUBDOMAINS = _HTTPS
    # Ters vekil (nginx) bu başlığı kendisi yazmalı; istemciden geleni silmelidir.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    # Konteyner ve vekil sağlık denetimi düz HTTP ile içeriden gelir.
    SECURE_REDIRECT_EXEMPT = [r"^saglik/$"]
    # Django DEBUG kapalıyken hataları yalnız ADMINS'e yollar; izleme gunicorn günlüğüne düşsün.
    # Biçim yalnız seviye/kaydedici/ileti: istek gövdesi ve kullanıcı bilgisi yazılmaz.
    LOGGING = {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {"kisa": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
        "handlers": {
            "stderr": {"class": "logging.StreamHandler", "formatter": "kisa", "level": "WARNING"}
        },
        # django.request 500'leri exc_info ile kaydeder; köke yayılıp izlemeyle yazılır.
        "root": {"handlers": ["stderr"], "level": "WARNING"},
        # K5: 4xx (403/404) her biri traceback'li WARNING yazmasın; 5xx ERROR olarak kalır.
        "loggers": {"django.request": {"level": "ERROR"}},
    }
# W021: HSTS ön yükleme listesine girmek geri alınması aylar süren kurum düzeyi bir karardır.
SILENCED_SYSTEM_CHECKS = ["security.W021"]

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
    # Üretimde statik dosyaları gunicorn sunar (uretim grubu); geliştirmede runserver.
    *(
        ["whitenoise.middleware.WhiteNoiseMiddleware"]
        if not DEBUG and find_spec("whitenoise")
        else []
    ),
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "simple_history.middleware.HistoryRequestMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
]
# K6: sayfalarda satır içi betik yok; yalnız kendi kökenimiz. PDF çerçevesi de aynı kökenden.
SECURE_CSP = {
    "default-src": [CSP.SELF],
    "img-src": [CSP.SELF, "data:", "blob:"],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.SELF],
    "form-action": [CSP.SELF],
    "frame-ancestors": [CSP.SELF],
}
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


def veritabani_ayari(adres: str) -> dict[str, object]:
    """DATABASE_URL'i Django ayarına çevirir; yalnız postgres:// ve sqlite:// desteklenir."""
    if not adres:
        return {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}
    # Ayrıştırma hataları adresi (ve içindeki parolayı) iletiye ya da izlemeye taşımaz.
    try:
        parca = urlsplit(adres)
        port = parca.port
    except ValueError:
        raise ImproperlyConfigured(
            "DATABASE_URL ayrıştırılamadı; parolada özel karakter varsa URL kodlayın."
        ) from None
    if parca.scheme == "sqlite":
        # sqlite:///goreli.sqlite3 ve sqlite:////mutlak/yol.sqlite3
        if not parca.path[1:]:
            raise ImproperlyConfigured("DATABASE_URL: sqlite:///dosya biçiminde olmalı.")
        return {"ENGINE": "django.db.backends.sqlite3", "NAME": unquote(parca.path[1:])}
    if parca.scheme not in {"postgres", "postgresql"}:
        raise ImproperlyConfigured("DATABASE_URL yalnız postgres:// ya da sqlite:// olabilir.")
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": unquote(parca.path.lstrip("/")),
        "USER": unquote(parca.username or ""),
        "PASSWORD": unquote(parca.password or ""),
        "HOST": parca.hostname or "",
        "PORT": str(port or ""),
        "OPTIONS": dict(parse_qsl(parca.query)),
        "CONN_MAX_AGE": int(os.environ.get("CONN_MAX_AGE", "60")),
        "CONN_HEALTH_CHECKS": True,
    }


DATABASES = {"default": veritabani_ayari(os.environ.get("DATABASE_URL", ""))}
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
# W-40: üye olma doğrulama ve şifre sıfırlama bağlantılarının ömrü.
PASSWORD_RESET_TIMEOUT = 60 * 60 * 24
OGRENCI_EPOSTA_ALAN_ADLARI = [
    alan.lower() for alan in _liste("OGRENCI_EPOSTA_ALAN_ADLARI", "ogr.balikesir.edu.tr")
]
# Ters vekil arkasında istemci IP'sinin geldiği başlık (ör. X-Real-IP); boşsa REMOTE_ADDR.
# Vekil bu başlığı kendisi yazmalı; istemciden geleni silmelidir.
ISTEMCI_IP_BASLIGI = os.environ.get("ISTEMCI_IP_BASLIGI", "").strip()
# Deneme sınırı sayaçları gunicorn işçileri arasında ortak olsun: üretimde veritabanı önbelleği
# (tablo açılışta createcachetable ile kurulur). Geliştirmede süreç belleği yeterli.
if not DEBUG:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.db.DatabaseCache",
            "LOCATION": "onbellek",
            # Varsayılan 300 kayıtta eleme başlar ve sınır sayaçları silinebilirdi.
            "OPTIONS": {"MAX_ENTRIES": 10000},
        }
    }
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
