from io import StringIO

import pytest
from basvurular.models import Basvuru, Kullanici
from django.contrib.auth import SESSION_KEY, authenticate, get_user_model
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import Client
from django.urls import reverse

SIFRE = "ornek-test-parolasi"
pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("rol", "adres", "baslik"),
    [
        (Kullanici.Rol.OGRENCI, "/basvurularim/", "Başvurularım"),
        (Kullanici.Rol.KOMISYON, "/komisyon/masa/", "Bekleyen başvuru yok"),
        (Kullanici.Rol.YONETICI, "/komisyon/", "Komisyon başvuruları"),
    ],
)
def test_eposta_ve_sifreyle_rol_sayfasina_girilir(
    client: Client, rol: Kullanici.Rol, adres: str, baslik: str
) -> None:
    kullanici = Kullanici.objects.create_user("Giris@ornek.test", SIFRE, rol=rol)
    yanit = client.post("/giris/", {"username": "GIRIS@ornek.test", "password": SIFRE})

    assert yanit.status_code == 302
    assert yanit.url == adres
    assert client.session[SESSION_KEY] == str(kullanici.pk)
    sayfa = client.get(adres)
    assert sayfa.status_code == 200
    assert baslik in sayfa.content.decode()


def test_yanlis_sifre_oturum_acmaz(client: Client) -> None:
    Kullanici.objects.create_user("giris@ornek.test", SIFRE)
    yanit = client.post("/giris/", {"username": "giris@ornek.test", "password": "yanlis"})
    assert yanit.status_code == 200
    assert yanit.context["form"].non_field_errors()
    assert SESSION_KEY not in client.session


def test_ogrenci_yalniz_kendi_basvuru_listesini_gorur(client: Client, ogrenci: Kullanici) -> None:
    diger_ogrenci = Kullanici.objects.create_user("baska-ogrenci@ornek.test")
    kendi = Basvuru.objects.create(ogrenci=ogrenci, staj_turu=Basvuru.StajTuru.ZORUNLU_1)
    Basvuru.objects.create(ogrenci=diger_ogrenci, staj_turu=Basvuru.StajTuru.ZORUNLU_2)
    assert client.get("/basvurularim/").url == "/giris/?next=/basvurularim/"

    client.force_login(ogrenci)
    assert client.get("/komisyon/").status_code == 403
    assert list(client.get("/basvurularim/").context["basvurular"]) == [kendi]


def test_komisyon_basvurulari_listeler(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    basvuru = Basvuru.objects.create(ogrenci=ogrenci, staj_turu=Basvuru.StajTuru.ZORUNLU_1)
    client.force_login(komisyon)
    assert list(client.get("/komisyon/").context["basvurular"]) == []
    assert list(client.get("/komisyon/", {"durum": ""}).context["basvurular"]) == [basvuru]
    assert client.get("/basvurularim/").status_code == 403


def test_cikis_oturumu_sonlandirir(client: Client, ogrenci: Kullanici) -> None:
    client.force_login(ogrenci)
    assert client.get("/cikis/").status_code == 405
    yanit = client.post("/cikis/")
    assert yanit.status_code == 302
    assert yanit.url == "/giris/"
    assert SESSION_KEY not in client.session


def test_kullanici_modeli_epostayi_benzersiz_tutar(ogrenci: Kullanici) -> None:
    assert get_user_model() is Kullanici
    assert ogrenci.ogrenci_no == ""
    with pytest.raises(IntegrityError), transaction.atomic():
        Kullanici.objects.create_user(ogrenci.email.upper())


def test_admin_kullanici_ekleme_ve_gecmis(client: Client) -> None:
    yonetici = Kullanici.objects.create_superuser("yonetici@ornek.test", SIFRE)
    client.force_login(yonetici)

    yanit = client.post(
        reverse("admin:basvurular_kullanici_add"),
        {
            "email": "ornek-ogrenci@ornek.test",
            "first_name": "Örnek",
            "last_name": "Öğrenci",
            "rol": Kullanici.Rol.OGRENCI,
            "usable_password": "true",
            "password1": SIFRE,
            "password2": SIFRE,
        },
    )
    assert yanit.status_code == 302
    ogrenci = Kullanici.objects.get(email="ornek-ogrenci@ornek.test")
    assert ogrenci.check_password(SIFRE)
    kayit = ogrenci.history.first()
    assert kayit.history_user == yonetici
    assert not hasattr(kayit, "password")
    assert (
        client.get(reverse("admin:basvurular_kullanici_history", args=[ogrenci.pk])).status_code
        == 200
    )
    ayrinti = reverse("admin:basvurular_kullanici_simple_history", args=[ogrenci.pk, kayit.pk])
    assert client.get(ayrinti).status_code == 200
    assert client.post(ayrinti).status_code == 405


def test_admin_rol_degisikliginde_komisyon_yetkileri_guncellenir(
    client: Client, ogrenci: Kullanici,
) -> None:
    client.force_login(Kullanici.objects.create_superuser("yonetici@ornek.test"))
    adres = reverse("admin:basvurular_kullanici_change", args=[ogrenci.pk])
    alanlar = {
        "email": ogrenci.email,
        "is_active": "on",
        "date_joined_0": "2026-01-01",
        "date_joined_1": "12:00:00",
    }
    assert client.post(adres, {**alanlar, "rol": Kullanici.Rol.KOMISYON}).status_code == 302
    komisyon = Kullanici.objects.get(pk=ogrenci.pk)
    assert komisyon.is_staff
    assert komisyon.has_perm("basvurular.view_itiraz")
    grup = komisyon.groups.get(name=Kullanici.KOMISYON_GRUBU)

    yanit = client.post(adres, {
        **alanlar, "rol": Kullanici.Rol.OGRENCI, "is_staff": "on", "groups": [grup.pk],
    })
    assert yanit.status_code == 302
    ogrenci = Kullanici.objects.get(pk=ogrenci.pk)
    assert not ogrenci.is_staff
    assert not ogrenci.has_perm("basvurular.view_itiraz")
    assert not ogrenci.groups.filter(pk=grup.pk).exists()


def test_admin_basvuru_durum_filtresi_ve_gecmis(client: Client, ogrenci: Kullanici) -> None:
    yonetici = Kullanici.objects.create_superuser("yonetici@ornek.test", SIFRE)
    client.force_login(yonetici)
    basvuru = Basvuru.objects.create(ogrenci=ogrenci, staj_turu=Basvuru.StajTuru.ZORUNLU_1)
    basvuru.gonder(ogrenci)
    basvuru.save()
    liste = reverse("admin:basvurular_basvuru_changelist")
    yanit = client.get(liste, {"durum__exact": Basvuru.Durum.ON_KONTROLDE})
    assert list(yanit.context["cl"].result_list) == [basvuru]
    yanit = client.get(liste, {"durum__exact": Basvuru.Durum.TASLAK})
    assert list(yanit.context["cl"].result_list) == []
    assert (
        client.get(reverse("admin:basvurular_basvuru_history", args=[basvuru.pk])).status_code
        == 200
    )
    kayit = basvuru.history.first()
    ayrinti = reverse("admin:basvurular_basvuru_simple_history", args=[basvuru.pk, kayit.pk])
    assert client.get(ayrinti).status_code == 200
    assert client.post(ayrinti).status_code == 405


def test_silinen_komisyon_uyesi_basvuru_gecmisinde_gorunur(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    basvuru = Basvuru.objects.create(
        ogrenci=ogrenci, staj_turu=Basvuru.StajTuru.ZORUNLU_1, durum=Basvuru.Durum.INCELEMEDE
    )
    basvuru.onayla(komisyon)
    basvuru.save()
    eposta = komisyon.email
    komisyon.delete()

    kayit = basvuru.history.first()
    assert kayit.history_user is None
    assert kayit.islem_yapan_eposta == eposta

    yonetici = Kullanici.objects.create_superuser("yonetici@ornek.test", SIFRE)
    client.force_login(yonetici)
    yanit = client.get(reverse("admin:basvurular_basvuru_history", args=[basvuru.pk]))
    assert yanit.status_code == 200
    assert eposta in yanit.content.decode()


def test_ornek_veri_komutu_tekrar_calistirilabilir(client: Client) -> None:
    ilk_cikti = StringIO()
    call_command("ornek_veri", stdout=ilk_cikti)
    ilk_kullanicilar = list(Kullanici.objects.order_by("pk").values_list("pk", "password"))
    ilk_basvurular = list(Basvuru.objects.values_list("pk", "durum"))
    ikinci_cikti = StringIO()
    call_command("ornek_veri", stdout=ikinci_cikti)

    assert len(ilk_kullanicilar) == 3
    assert len(ilk_basvurular) == 1
    assert list(Kullanici.objects.order_by("pk").values_list("pk", "password")) == ilk_kullanicilar
    assert list(Basvuru.objects.values_list("pk", "durum")) == ilk_basvurular
    assert "geçici şifre" not in ikinci_cikti.getvalue()

    for satir in ilk_cikti.getvalue().splitlines()[:3]:
        email, sifre = satir.split(" — geçici şifre: ")
        assert email.endswith("@ornek.test")
        assert authenticate(email=email, password=sifre) is not None

    komisyon = Kullanici.objects.get(rol=Kullanici.Rol.KOMISYON)
    client.force_login(komisyon)
    assert client.get(reverse("admin:basvurular_itiraz_changelist")).status_code == 200


@pytest.mark.django_db
def test_bulunamayan_sayfa_kendi_kabugunda(client: Client, ogrenci: Kullanici) -> None:
    client.force_login(ogrenci)
    yanit = client.get("/boyle-bir-sayfa-yok/")
    sayfa = yanit.content.decode()
    assert yanit.status_code == 404 and "Sayfa bulunamadı" in sayfa
    assert f'href="{reverse("anasayfa")}">Ana sayfaya dön' in sayfa
