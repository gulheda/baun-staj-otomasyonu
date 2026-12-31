"""Django testlerinde uygulama ayarları yüklenmeden önce sabit bir test anahtarı kullan."""

from base64 import urlsafe_b64encode
from unittest.mock import patch

_TEST_ORTAMI = {
    "TC_KIMLIK_ANAHTARI": urlsafe_b64encode(bytes(32)).decode(),
    "SECRET_KEY": "test-anahtari-yalniz-testlerde",
    # Test istemcisi düz HTTP ile ister; HTTPS yönlendirmesi her yanıtı 301 yapardı.
    "SECURE_SSL_REDIRECT": "0",
}
with patch.dict("os.environ", _TEST_ORTAMI):
    from config.settings import *  # noqa: F403

# Testlerde collectstatic çalışmaz; manifest aranmasın.
STORAGES = STORAGES | {  # noqa: F405
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}
}
# Yerelde uretim grubu kuruluysa da testler aynı ara katmanlarla çalışsın.
MIDDLEWARE = [m for m in MIDDLEWARE if not m.startswith("whitenoise.")]  # noqa: F405
# Testler önbellek tablosu olmadan da (veritabanısız testlerde) çalışsın.
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
