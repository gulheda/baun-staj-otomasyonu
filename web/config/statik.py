import os

from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import StaticFilesStorage


class SurumluStatik(StaticFilesStorage):
    """Geliştirmede adrese dosyanın değişme zamanını ekler; tarayıcı eski kopyayı kullanmaz."""

    def url(self, name: str) -> str:
        adres = super().url(name)
        yol = finders.find(name)
        # Yazı tipi site.css içinden eksiz istenir; ek koyarsak ön yükleme iki kez indirir.
        if not yol or name.endswith(".woff2"):
            return adres
        return f"{adres}?v={os.stat(yol).st_mtime_ns:x}"
