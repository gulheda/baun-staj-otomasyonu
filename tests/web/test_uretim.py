"""W-37: üretim ayarları, sağlık adresi, medya erişimi ve iş kuyruğu yarışı."""

import re
import runpy
from base64 import urlsafe_b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from threading import Barrier
from unittest.mock import Mock, patch

import pytest
import yaml
from basvurular import bot_dizini, denetim
from basvurular.models import Basvuru, DenetimIsi, Kullanici
from config import settings as ayarlar
from config import urls
from django.core.exceptions import ImproperlyConfigured
from django.db import OperationalError, connection, connections, transaction
from django.test import Client

_AYAR_DOSYASI = Path(ayarlar.__file__)
_DEPLOY = Path(ayarlar.BASE_DIR).parent / "deploy"
_ANAHTAR = urlsafe_b64encode(bytes(32)).decode()


def _ayarlari_yukle(**ortam: str) -> dict:
    with patch.dict("os.environ", ortam, clear=True):
        return runpy.run_path(str(_AYAR_DOSYASI))


def test_uretimde_secret_key_yoksa_acilmaz() -> None:
    with pytest.raises(ImproperlyConfigured, match="SECRET_KEY"):
        _ayarlari_yukle(DEBUG="0", TC_KIMLIK_ANAHTARI=_ANAHTAR)


def test_uretim_guvenlik_ayarlari() -> None:
    sonuc = _ayarlari_yukle(
        DEBUG="0", SECRET_KEY="x" * 50, TC_KIMLIK_ANAHTARI=_ANAHTAR,
        ALLOWED_HOSTS="staj.ornek.edu.tr", CSRF_TRUSTED_ORIGINS="https://staj.ornek.edu.tr",
    )
    assert sonuc["ALLOWED_HOSTS"] == ["staj.ornek.edu.tr"]
    assert sonuc["CSRF_TRUSTED_ORIGINS"] == ["https://staj.ornek.edu.tr"]
    assert sonuc["SESSION_COOKIE_SECURE"] and sonuc["CSRF_COOKIE_SECURE"]
    assert sonuc["SECURE_SSL_REDIRECT"] and sonuc["SECURE_HSTS_SECONDS"] > 0
    assert sonuc["DATABASES"]["default"]["ENGINE"] == "django.db.backends.sqlite3"
    assert sonuc["LOGGING"]["root"]["handlers"] == ["stderr"]


def test_https_kapaliyken_cerezler_ve_hsts_de_kapanir() -> None:
    # Secure çerez düz HTTP'de saklanmaz: tek anahtar hepsini birlikte kapatır.
    sonuc = _ayarlari_yukle(
        DEBUG="0", SECRET_KEY="x" * 50, TC_KIMLIK_ANAHTARI=_ANAHTAR, SECURE_SSL_REDIRECT="0"
    )
    assert not sonuc["SECURE_SSL_REDIRECT"]
    assert not sonuc["SESSION_COOKIE_SECURE"] and not sonuc["CSRF_COOKIE_SECURE"]
    assert sonuc["SECURE_HSTS_SECONDS"] == 0


def test_host_listesi_bosluklari_kirpilir() -> None:
    sonuc = _ayarlari_yukle(
        DEBUG="1", TC_KIMLIK_ANAHTARI=_ANAHTAR, ALLOWED_HOSTS="a.edu.tr, localhost ,",
        CSRF_TRUSTED_ORIGINS=" https://a.edu.tr ",
    )
    assert sonuc["ALLOWED_HOSTS"] == ["a.edu.tr", "localhost"]
    assert sonuc["CSRF_TRUSTED_ORIGINS"] == ["https://a.edu.tr"]


def test_uretim_bot_dizini_yolu_kvkk_denetiminden_gecer(settings) -> None:
    # Konteynerde proje kökü /app; 'veri' içeren yol bot_dizini tarafından reddedilir.
    yol = re.search(r"^ENV BOT_DIZIN_YOLU=(\S+)$", (_DEPLOY / "Dockerfile").read_text(), re.M)[1]
    hacimler = yaml.safe_load((_DEPLOY / "compose.yaml").read_text())["x-uygulama"]["volumes"]
    assert any(yol.startswith(h.split(":")[1] + "/") for h in hacimler)
    settings.BASE_DIR = Path("/app/web")
    assert bot_dizini._guvenli_yol(Path(yol)) == Path(yol)
    with pytest.raises(ValueError):
        bot_dizini._guvenli_yol(Path("/app/veri/bot_dizini.sqlite3"))


def test_gelistirmede_ayarlar_bugunku_gibi() -> None:
    sonuc = _ayarlari_yukle(DEBUG="1", TC_KIMLIK_ANAHTARI=_ANAHTAR)
    assert sonuc["SECRET_KEY"]
    assert "SESSION_COOKIE_SECURE" not in sonuc
    assert sonuc["DATABASES"]["default"] == {
        "ENGINE": "django.db.backends.sqlite3", "NAME": ayarlar.BASE_DIR / "db.sqlite3"
    }


def test_database_url_ayristirma() -> None:
    pg = ayarlar.veritabani_ayari("postgres://staj:p%40rola@db.ornek:5433/staj?sslmode=require")
    assert pg["ENGINE"] == "django.db.backends.postgresql"
    assert (pg["NAME"], pg["USER"], pg["PASSWORD"]) == ("staj", "staj", "p@rola")
    assert (pg["HOST"], pg["PORT"], pg["OPTIONS"]) == ("db.ornek", "5433", {"sslmode": "require"})
    assert pg["CONN_MAX_AGE"] > 0 and pg["CONN_HEALTH_CHECKS"] is True
    assert ayarlar.veritabani_ayari("postgresql://db/staj")["PORT"] == ""
    assert ayarlar.veritabani_ayari("sqlite:////var/staj/db.sqlite3")["NAME"] == (
        "/var/staj/db.sqlite3"
    )
    assert ayarlar.veritabani_ayari("sqlite:///db.sqlite3")["NAME"] == "db.sqlite3"
    with pytest.raises(ImproperlyConfigured):
        ayarlar.veritabani_ayari("mysql://db/staj")
    with pytest.raises(ImproperlyConfigured):
        ayarlar.veritabani_ayari("sqlite://db.sqlite3")
    # Kodlanmamış özel karakterli parola: ileti parolayı içermez.
    with pytest.raises(ImproperlyConfigured) as hata:
        ayarlar.veritabani_ayari("postgres://staj:gizli#parola@db:5432/staj")
    assert "gizli" not in str(hata.value) and hata.value.__cause__ is None


@pytest.mark.django_db
def test_saglik_veritabani_varken_200(client: Client) -> None:
    yanit = client.get("/saglik/")
    assert yanit.status_code == 200 and yanit.content == b"tamam"


def test_saglik_veritabani_yokken_503(client: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    bozuk = Mock(cursor=Mock(side_effect=OperationalError("baglanti yok: gizli-ayrinti")))
    monkeypatch.setattr(urls, "connection", bozuk)
    yanit = client.get("/saglik/")
    assert yanit.status_code == 503 and b"gizli" not in yanit.content


@pytest.mark.django_db
def test_medya_herkese_acik_servis_edilmez(client: Client, settings, tmp_path: Path) -> None:
    settings.DEBUG = False
    settings.MEDIA_ROOT = tmp_path
    (tmp_path / "basvurular/1").mkdir(parents=True)
    (tmp_path / "basvurular/1/belge.pdf").write_bytes(b"%PDF-1.4 ornek")
    assert client.get("/medya/basvurular/1/belge.pdf").status_code == 404
    client.force_login(Kullanici.objects.create_user("k@ornek.test", rol=Kullanici.Rol.KOMISYON))
    assert client.get("/medya/basvurular/1/belge.pdf").status_code == 404
    # Yetkisiz indirme: test_basvuru_belgeleri.test_belge_indirme_yetkisi_ve_erisim_kaydi


def _isler(sayi: int) -> list[DenetimIsi]:
    basvuru = Basvuru.objects.create(
        ogrenci=Kullanici.objects.create_user("o@ornek.test"),
        staj_turu=Basvuru.StajTuru.ZORUNLU_1,
        baslangic_tarihi=date(2026, 8, 3),
        bitis_tarihi=date(2026, 8, 28),
    )
    return [
        DenetimIsi.objects.create(basvuru=basvuru, tur=DenetimIsi.Tur.EK1_URETIM)
        for _ in range(sayi)
    ]


@pytest.mark.django_db
def test_yarisan_iki_isci_ayni_isi_almaz(monkeypatch: pytest.MonkeyPatch) -> None:
    ilk, ikinci = _isler(2)
    rakip: list[DenetimIsi | None] = []

    class ArayaGiren:
        # İlk işçi işi seçtikten sonra, almadan önce ikinci işçi araya girer.
        @staticmethod
        def atomic():
            if not rakip:
                rakip.append(None)
                rakip[0] = denetim.bekleyen_isi_al()
            return transaction.atomic()

    monkeypatch.setattr(denetim, "transaction", ArayaGiren)
    alinan = denetim.bekleyen_isi_al()
    assert rakip[0] is not None and rakip[0].pk == ilk.pk
    assert alinan is not None and alinan.pk == ikinci.pk
    assert set(DenetimIsi.objects.values_list("deneme_sayisi", flat=True)) == {1}


@pytest.mark.django_db(transaction=True)
def test_eszamanli_iki_isci_tek_isi_bir_kez_alir() -> None:
    if connection.vendor != "postgresql":
        pytest.skip("Gerçek satır kilidi yarışı yalnız PostgreSQL'de (CI) sınanır.")
    (is_,) = _isler(1)
    engel = Barrier(2)

    def isci() -> int | None:
        try:
            engel.wait(timeout=10)
            alinan = denetim.bekleyen_isi_al()
            return alinan.pk if alinan else None
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as havuz:
        sonuclar = [f.result(timeout=30) for f in [havuz.submit(isci), havuz.submit(isci)]]
    assert sorted(sonuclar, key=str) == sorted([is_.pk, None], key=str)
    assert DenetimIsi.objects.get().deneme_sayisi == 1


def test_uretimde_deneme_sayaclari_isciler_arasinda_ortak() -> None:
    # W-40: gunicorn işçileri ayrı süreç; süreç belleğindeki sayaç sınırı işçi sayısıyla çarpardı.
    sonuc = _ayarlari_yukle(DEBUG="0", SECRET_KEY="x" * 50, TC_KIMLIK_ANAHTARI=_ANAHTAR)
    assert sonuc["CACHES"]["default"]["BACKEND"] == "django.core.cache.backends.db.DatabaseCache"
    assert sonuc["OGRENCI_EPOSTA_ALAN_ADLARI"] == ["ogr.balikesir.edu.tr"]
    assert "createcachetable" in (_DEPLOY / "Dockerfile").read_text()
    assert "createcachetable" in (_DEPLOY / "systemd/staj-web.service").read_text()
    sonuc = _ayarlari_yukle(
        DEBUG="0", SECRET_KEY="x" * 50, TC_KIMLIK_ANAHTARI=_ANAHTAR,
        OGRENCI_EPOSTA_ALAN_ADLARI=" Ogr.Balikesir.edu.tr , ogr.ornek.edu.tr",
    )
    assert sonuc["OGRENCI_EPOSTA_ALAN_ADLARI"] == ["ogr.balikesir.edu.tr", "ogr.ornek.edu.tr"]
