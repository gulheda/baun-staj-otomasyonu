from datetime import datetime, timedelta

import pytest
from basvurular.models import Kullanici
from django.utils import timezone


@pytest.fixture(autouse=True)
def hizli_sifre_karma(settings) -> None:
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture(autouse=True)
def gecici_bot_dizini(settings, tmp_path) -> None:
    # Tanıtım verisi ve komisyon işlemleri SSS dizinini yazar: geliştirme dosyasına değil.
    settings.BOT_DIZIN_YOLU = tmp_path / "bot.sqlite3"


@pytest.fixture
def ogrenci(db) -> Kullanici:
    return Kullanici.objects.create_user("ogrenci@ornek.test")


@pytest.fixture
def komisyon(db) -> Kullanici:
    return Kullanici.objects.create_user("komisyon@ornek.test", rol=Kullanici.Rol.KOMISYON)


@pytest.fixture
def bugunu_sabitle(monkeypatch: pytest.MonkeyPatch):
    """Django saatini verilen güne taşır; saat akmaya devam eder."""
    gercek = timezone.now

    def sabitle(yil: int, ay: int, gun: int) -> None:
        hedef = timezone.make_aware(datetime(yil, ay, gun, 12))
        fark: timedelta = hedef - gercek()
        monkeypatch.setattr(timezone, "now", lambda: gercek() + fark)

    return sabitle
