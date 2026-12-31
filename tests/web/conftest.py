from datetime import datetime, timedelta

import pytest
from basvurular.models import Kullanici
from django.core.cache import cache
from django.db.backends.base.base import BaseDatabaseWrapper
from django.utils import timezone


@pytest.fixture(autouse=True)
def test_islemindeki_baglantiyi_kapatma(monkeypatch: pytest.MonkeyPatch) -> None:
    # Üretimde close_old_connections (işçi döngüsü, request_finished) hiç işlem içinde çalışmaz;
    # testte her şey geri alınan bir işlemde koşar ve PostgreSQL bağlantısı kapanınca sonraki
    # sorgular "the connection is closed" verir. SQLite bellek içi bağlantıyı zaten kapatmaz.
    gercek = BaseDatabaseWrapper.close_if_unusable_or_obsolete

    def kapat(self: BaseDatabaseWrapper) -> None:
        if not self.in_atomic_block:
            gercek(self)

    monkeypatch.setattr(BaseDatabaseWrapper, "close_if_unusable_or_obsolete", kapat)


@pytest.fixture(autouse=True)
def deneme_sayaclarini_sifirla() -> None:
    # Giriş/üye olma sınır sayaçları süreç belleğinde; testler birbirini etkilemesin.
    cache.clear()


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
