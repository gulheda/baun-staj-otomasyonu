import os
from pathlib import Path

from django.templatetags.static import static


def test_gelistirmede_statik_adres_dosya_degisince_degisir(settings, tmp_path: Path) -> None:
    settings.STORAGES = settings.STORAGES | {
        "staticfiles": {"BACKEND": "config.statik.SurumluStatik"}
    }
    settings.STATICFILES_DIRS = [tmp_path]
    dosya = tmp_path / "deneme.css"
    dosya.write_text("a{}")
    os.utime(dosya, (1, 1))
    ilk = static("deneme.css")
    os.utime(dosya, (2, 2))

    assert ilk.startswith("/static/deneme.css?v=")
    assert static("deneme.css") != ilk
    assert "?v=" in static("basvurular/site.css")
    assert "?" not in static("basvurular/fonts/SchibstedGrotesk-wght.woff2")
