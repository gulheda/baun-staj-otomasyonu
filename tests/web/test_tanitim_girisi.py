import pytest
from basvurular.models import Basvuru, Kullanici
from django.apps import apps
from django.contrib.auth import SESSION_KEY
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.test import Client

ADRES = "/giris/tanitim/"
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def tanitim_acik(settings) -> None:
    settings.DEMO_GIRIS = True
    cache.clear()


def _gir(client: Client, no: str, **ek: str):
    return client.post(ADRES, {"ogrenci_no": no}, **ek)


def test_kapaliyken_404_ve_sayfada_bolum_yok(client: Client, settings) -> None:
    settings.DEMO_GIRIS = False
    assert client.get(ADRES).status_code == 404
    assert _gir(client, "123456").status_code == 404
    sayfa = client.get("/giris/").content.decode()
    assert "Tanıtım" not in sayfa
    assert "TANITIM MODU" not in sayfa
    assert not Kullanici.objects.exists()


def test_yeni_numara_hesap_acar_ikinci_giris_ayni_hesaptir(client: Client) -> None:
    assert "öğrenci numarasıyla gir" in client.get("/giris/").content.decode()
    yanit = _gir(client, "123456")
    assert (yanit.status_code, yanit.url) == (302, "/basvurularim/")
    hesap = Kullanici.objects.get()
    assert hesap.email == "123456@demo.invalid"
    assert hesap.ogrenci_no == "123456"
    assert hesap.rol == Kullanici.Rol.OGRENCI
    assert not hesap.has_usable_password()
    assert "TANITIM MODU" in client.get(yanit.url).content.decode()

    client.logout()
    _gir(client, "123456")
    assert client.session[SESSION_KEY] == str(hesap.pk)
    assert Kullanici.objects.count() == 1


def test_mevcut_ogrenci_hesabina_girilir(client: Client) -> None:
    hesap = Kullanici.objects.create_user("var@ornek.test", ogrenci_no="123456")
    _gir(client, "123456")
    assert client.session[SESSION_KEY] == str(hesap.pk)
    assert Kullanici.objects.count() == 1


@pytest.mark.parametrize("no", ["12345a", "12345", "1234567890123", "١٢٣٤٥٦", ""])
def test_gecersiz_numara_reddedilir(client: Client, no: str) -> None:
    assert _gir(client, no).status_code == 400
    assert SESSION_KEY not in client.session
    assert not Kullanici.objects.exists()


@pytest.mark.parametrize(
    "alanlar",
    [
        {"rol": Kullanici.Rol.KOMISYON},
        {"rol": Kullanici.Rol.YONETICI},
        {"is_superuser": True},
        {"is_active": False},
    ],
)
def test_yetkili_veya_kapali_hesaba_girilemez(client: Client, alanlar: dict) -> None:
    # Aynı numarada daha eski bir öğrenci hesabı olsa da reddedilir.
    Kullanici.objects.create_user("ogrenci@ornek.test", ogrenci_no="123456")
    Kullanici.objects.create_user("yetkili@ornek.test", ogrenci_no="123456", **alanlar)
    assert _gir(client, "123456").status_code == 400
    assert SESSION_KEY not in client.session
    assert Kullanici.objects.count() == 2


def test_tanitim_ogrencisi_baskasinin_basvurusunu_goremez(
    client: Client, ogrenci: Kullanici
) -> None:
    basvuru = Basvuru.objects.create(ogrenci=ogrenci, staj_turu=Basvuru.StajTuru.ZORUNLU_1)
    _gir(client, "123456")
    assert client.get(f"/basvurular/{basvuru.pk}/").status_code == 404
    assert not client.get("/basvurularim/").context["basvurular"]


def test_ip_basina_dakikada_on_deneme(client: Client) -> None:
    for sira in range(10):
        assert _gir(client, f"10000{sira}").status_code == 302
    assert _gir(client, "200000").status_code == 429
    assert not Kullanici.objects.filter(ogrenci_no="200000").exists()
    assert _gir(client, "200000", REMOTE_ADDR="10.0.0.2").status_code == 302


def test_csrf_zorunlu() -> None:
    assert _gir(Client(enforce_csrf_checks=True), "123456").status_code == 403


@pytest.mark.parametrize("debug", [False, True])
def test_debug_kapaliyken_uygulama_baslamaz(settings, debug: bool) -> None:
    """W-41 Ö1: DEBUG kapalıyken DEMO_GIRIS açıksa uygulama başlamaz."""
    settings.DEBUG = debug
    if debug:
        apps.get_app_config("basvurular").ready()
        return
    with pytest.raises(ImproperlyConfigured, match="DEMO_GIRIS"):
        apps.get_app_config("basvurular").ready()
