"""Django testlerinde uygulama ayarları yüklenmeden önce sabit bir test anahtarı kullan."""

from base64 import urlsafe_b64encode
from unittest.mock import patch

with patch.dict("os.environ", TC_KIMLIK_ANAHTARI=urlsafe_b64encode(bytes(32)).decode()):
    from config.settings import *  # noqa: F403

# Testlerde collectstatic çalışmaz; manifest aranmasın.
STORAGES = STORAGES | {  # noqa: F405
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}
}
