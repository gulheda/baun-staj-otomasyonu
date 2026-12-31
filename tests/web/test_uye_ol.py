"""W-40: öğrencinin üye olması, e-posta doğrulaması, şifre sıfırlama ve deneme sınırı."""

import re
from datetime import datetime, timedelta

import pytest
from basvurular import hesap
from basvurular.models import Kullanici
from django.contrib.auth import SESSION_KEY
from django.core.mail import EmailMessage
from django.test import Client
from django.urls import reverse

pytestmark = pytest.mark.django_db

SIFRE = "Kiraz-Bahce-2027"
ADRES = "202313709001@ogr.balikesir.edu.tr"


@pytest.fixture(autouse=True)
def site(settings) -> None:
    settings.SITE_URL = "https://staj.ornek.test/"
    settings.DEFAULT_FROM_EMAIL = "staj@ornek.test"
    settings.OGRENCI_EPOSTA_ALAN_ADLARI = ["ogr.balikesir.edu.tr"]
    settings.ISTEMCI_IP_BASLIGI = ""


def _veri(**ek: str) -> dict[str, str]:
    return {
        "ad_soyad": "Deniz Yıldız Kaya", "ogrenci_no": "202313709001", "email": ADRES,
        "sifre": SIFRE, "sifre_tekrar": SIFRE, "aydinlatma_okundu": "on", **ek,
    }


def _uye_ol(client: Client, **ek: str):
    return client.post(reverse("uye_ol"), _veri(**ek))


def _baglanti(eposta: EmailMessage) -> str:
    adres = re.search(r"https://staj\.ornek\.test(/\S+)", eposta.body)[1]
    return adres


def test_kayit_pasif_hesap_acar_baglantiyla_etkinlesir_ve_giris_yapilir(
    client: Client, mailoutbox: list[EmailMessage]
) -> None:
    yanit = _uye_ol(client)
    assert (yanit.status_code, yanit.url) == (302, reverse("uye_ol_gonderildi"))
    kisi = Kullanici.objects.get(email=ADRES)
    assert not kisi.is_active and kisi.dogrulama_bekliyor
    assert (kisi.rol, kisi.is_staff, kisi.is_superuser) == (Kullanici.Rol.OGRENCI, False, False)
    assert (kisi.first_name, kisi.last_name, kisi.ogrenci_no) == (
        "Deniz Yıldız", "Kaya", "202313709001"
    )
    assert [e.to for e in mailoutbox] == [[ADRES]]
    yol = _baglanti(mailoutbox[0])
    assert yol.startswith("/uye-ol/dogrula/")

    # Doğrulanmamış hesapla giriş olmaz.
    giris = client.post(reverse("giris"), {"username": ADRES, "password": SIFRE})
    assert giris.status_code == 200 and SESSION_KEY not in client.session

    # Bağlantıyı açmak (e-posta tarayıcısının ön yüklemesi) hesabı etkinleştirmez.
    assert client.get(yol).status_code == 200
    kisi.refresh_from_db()
    assert not kisi.is_active
    assert client.post(yol, {"sifre": "yanlis-sifre"}).status_code == 400
    yanit = client.post(yol, {"sifre": SIFRE})
    assert (yanit.status_code, yanit.url) == (302, reverse("anasayfa"))
    kisi.refresh_from_db()
    assert kisi.is_active and not kisi.dogrulama_bekliyor
    assert client.session[SESSION_KEY] == str(kisi.pk)

    # Bağlantı ikinci kez kullanılamaz; şifreyle giriş çalışır.
    client.logout()
    assert client.get(yol).status_code == 400
    giris = client.post(reverse("giris"), {"username": ADRES, "password": SIFRE})
    assert giris.status_code == 302 and client.session[SESSION_KEY] == str(kisi.pk)


def test_suresi_gecmis_ve_bozuk_baglanti_reddedilir(
    client: Client, mailoutbox: list[EmailMessage], monkeypatch: pytest.MonkeyPatch, settings
) -> None:
    _uye_ol(client)
    yol = _baglanti(mailoutbox[0])
    uid, belirtec = yol.strip("/").split("/")[-2:]
    for bozuk in (
        f"/uye-ol/dogrula/{uid}/{belirtec[:-1]}x/",
        f"/uye-ol/dogrula/{uid}/yok-boyle-bir-belirtec/",
        f"/uye-ol/dogrula/!!/{belirtec}/",
        f"/uye-ol/dogrula/OTk5OTk/{belirtec}/",
    ):
        assert client.get(bozuk).status_code == 400, bozuk
        assert client.post(bozuk, {"sifre": SIFRE}).status_code == 400, bozuk

    sonra = datetime.now() + timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT + 60)
    monkeypatch.setattr(hesap.dogrulama_belirteci, "_now", lambda: sonra)
    assert client.get(yol).status_code == 400
    assert client.post(yol, {"sifre": SIFRE}).status_code == 400
    assert not Kullanici.objects.get(email=ADRES).is_active


@pytest.mark.parametrize(
    ("ek", "alan"),
    [
        ({"email": "ogrenci@gmail.com"}, "email"),
        ({"email": "hoca@balikesir.edu.tr"}, "email"),
        ({"email": "x@sahte-ogr.balikesir.edu.tr"}, "email"),
        ({"aydinlatma_okundu": ""}, "aydinlatma_okundu"),
        ({"sifre": "12345678", "sifre_tekrar": "12345678"}, "sifre"),
        ({"sifre": "kisa", "sifre_tekrar": "kisa"}, "sifre"),
        ({"sifre_tekrar": SIFRE + "x"}, "sifre_tekrar"),
        ({"ogrenci_no": "12ab"}, "ogrenci_no"),
        ({"ad_soyad": "Deniz"}, "ad_soyad"),
    ],
)
def test_gecersiz_kayit_reddedilir(
    client: Client, mailoutbox: list[EmailMessage], ek: dict[str, str], alan: str
) -> None:
    yanit = _uye_ol(client, **ek)
    assert yanit.status_code == 400
    assert alan in yanit.context["form"].errors
    assert not Kullanici.objects.exists() and not mailoutbox


def test_formdan_rol_ve_yetki_gonderilse_de_ogrenci_acilir(client: Client) -> None:
    _uye_ol(client, rol="YONETICI", is_staff="on", is_superuser="on", is_active="on")
    kisi = Kullanici.objects.get()
    assert kisi.rol == Kullanici.Rol.OGRENCI
    assert not (kisi.is_staff or kisi.is_superuser or kisi.is_active)
    assert not kisi.groups.exists()


def _sayfa(client: Client, yanit) -> tuple[int, str, str]:
    return yanit.status_code, yanit.url, client.get(yanit.url).content.decode()


def test_kayitli_ve_kayitsiz_adres_icin_kayit_ve_sifirlama_yaniti_ayni(
    client: Client, mailoutbox: list[EmailMessage]
) -> None:
    Kullanici.objects.create_user(ADRES, SIFRE, ogrenci_no="202313709001")
    Kullanici.objects.create_user(
        "kapali@ogr.balikesir.edu.tr", SIFRE, ogrenci_no="202313709003", is_active=False
    )
    yeni = "202313709002@ogr.balikesir.edu.tr"

    kayitli = _sayfa(client, _uye_ol(client, ogrenci_no="202313709009"))
    kayitsiz = _sayfa(client, _uye_ol(client, email=yeni, ogrenci_no="202313709002"))
    kapali = _sayfa(client, _uye_ol(
        client, email="kapali@ogr.balikesir.edu.tr", ogrenci_no="202313709008"
    ))
    assert kayitli == kayitsiz == kapali
    # Kayıtlı adrese "hesabın var" e-postası gider, hesap değişmez; kapalı hesap açılmaz.
    assert [e.to for e in mailoutbox] == [[ADRES], [yeni]]
    assert "zaten" in mailoutbox[0].subject and "/sifremi-unuttum/" in mailoutbox[0].body
    assert Kullanici.objects.get(email=ADRES).ogrenci_no == "202313709001"
    assert not Kullanici.objects.get(email="kapali@ogr.balikesir.edu.tr").is_active

    mailoutbox.clear()
    adres = reverse("sifre_sifirla")
    sifirla_kayitli = _sayfa(client, client.post(adres, {"email": ADRES}))
    sifirla_kayitsiz = _sayfa(client, client.post(adres, {"email": "yok@ogr.balikesir.edu.tr"}))
    assert sifirla_kayitli == sifirla_kayitsiz
    assert [e.to for e in mailoutbox] == [[ADRES]]


def test_dogrulanmamis_adresle_yeniden_kayit_yeni_baglanti_gonderir(
    client: Client, mailoutbox: list[EmailMessage]
) -> None:
    # Biri başkasının adresiyle kayıt açtıysa adres sahibinin kaydı geçerli olur.
    _uye_ol(client, sifre="Baska-Sifre-9911", sifre_tekrar="Baska-Sifre-9911")
    _uye_ol(client)
    assert Kullanici.objects.count() == 1
    eski, yeni = (_baglanti(e) for e in mailoutbox)
    assert client.get(eski).status_code == 400
    assert client.post(yeni, {"sifre": "Baska-Sifre-9911"}).status_code == 400
    assert client.post(yeni, {"sifre": SIFRE}).status_code == 302
    assert Kullanici.objects.get().is_active


def test_ogrenci_numarasi_tekil_mesaj_genel(
    client: Client, mailoutbox: list[EmailMessage]
) -> None:
    Kullanici.objects.create_user("eski@ogr.balikesir.edu.tr", ogrenci_no="202313709001")
    yanit = _uye_ol(client)
    assert yanit.status_code == 400
    assert yanit.context["form"].errors["ogrenci_no"] == [hesap.NUMARA_KULLANILAMAZ]
    assert Kullanici.objects.count() == 1 and not mailoutbox


def test_bekleyen_iki_kayittan_yalniz_biri_etkinlesir(
    client: Client, mailoutbox: list[EmailMessage]
) -> None:
    # Bekleyen kayıt numarayı tutmaz; ilk etkinleşen alır, ikincisi genel mesajla reddedilir.
    _uye_ol(client)
    _uye_ol(client, email="ikinci@ogr.balikesir.edu.tr")
    birinci, ikinci = (_baglanti(e) for e in mailoutbox)
    assert client.post(ikinci, {"sifre": SIFRE}).status_code == 302
    client.logout()
    yanit = client.post(birinci, {"sifre": SIFRE})
    assert yanit.status_code == 400
    assert hesap.NUMARA_KULLANILAMAZ in yanit.content.decode()
    assert not Kullanici.objects.get(email=ADRES).is_active


def test_sifirlama_baglantisi_sifreyi_degistirir_ikinci_kez_kullanilamaz(
    client: Client, mailoutbox: list[EmailMessage]
) -> None:
    kisi = Kullanici.objects.create_user(ADRES, SIFRE, first_name="Deniz")
    # Bağlantı istekteki Host'tan değil SITE_URL'den kurulur.
    yanit = client.post(reverse("sifre_sifirla"), {"email": ADRES.upper()}, HTTP_HOST="localhost")
    assert yanit.url == reverse("sifre_sifirla_gonderildi")
    (eposta,) = mailoutbox
    assert "localhost" not in eposta.body and "&#x27;" not in eposta.body
    yol = _baglanti(eposta)
    assert yol.startswith("/sifre/")

    form = client.get(yol, follow=True)
    assert form.status_code == 200 and form.context["validlink"]
    yeni = "Yeni-Ceviz-Agaci-41"
    yanit = client.post(
        form.redirect_chain[-1][0], {"new_password1": yeni, "new_password2": yeni}
    )
    assert yanit.url == reverse("sifre_yenilendi")
    kisi.refresh_from_db()
    assert kisi.check_password(yeni)

    ikinci = client.get(yol, follow=True)
    assert not ikinci.context["validlink"]
    assert "Bağlantı geçersiz" in ikinci.content.decode()


def test_sifirlamada_zayif_sifre_reddedilir(
    client: Client, mailoutbox: list[EmailMessage]
) -> None:
    kisi = Kullanici.objects.create_user(ADRES, SIFRE)
    client.post(reverse("sifre_sifirla"), {"email": ADRES})
    form = client.get(_baglanti(mailoutbox[0]), follow=True)
    yanit = client.post(
        form.redirect_chain[-1][0], {"new_password1": "12345678", "new_password2": "12345678"}
    )
    assert yanit.status_code == 200 and yanit.context["form"].errors
    kisi.refresh_from_db()
    assert kisi.check_password(SIFRE)


def test_kayit_ve_sifirlama_eposta_basina_sinir_429(
    client: Client, mailoutbox: list[EmailMessage]
) -> None:
    for _ in range(hesap.EPOSTA_SINIRI):
        assert _uye_ol(client).status_code == 302
    yanit = _uye_ol(client)
    assert yanit.status_code == 429 and hesap.COK_DENEME in yanit.content.decode()
    assert len(mailoutbox) == hesap.EPOSTA_SINIRI

    adres = reverse("sifre_sifirla")
    for _ in range(hesap.EPOSTA_SINIRI):
        assert client.post(adres, {"email": ADRES}).status_code == 302
    assert client.post(adres, {"email": ADRES}).status_code == 429
    # Büyük harf aynı adres sayılır; başka adres etkilenmez.
    assert client.post(adres, {"email": ADRES.upper()}).status_code == 429
    assert client.post(adres, {"email": "baska@ogr.balikesir.edu.tr"}).status_code == 302


def test_ip_basina_sinir_429_ve_vekil_basligi(client: Client, settings) -> None:
    adres = reverse("sifre_sifirla")
    for sira in range(hesap.IP_SINIRI):
        assert client.post(adres, {"email": f"k{sira}@ogr.balikesir.edu.tr"}).status_code == 302
    assert client.post(adres, {"email": "son@ogr.balikesir.edu.tr"}).status_code == 429

    # Vekil arkasında sayaç istemci IP'sine göre tutulur; başlık ayarlı değilse dikkate alınmaz.
    assert client.post(
        adres, {"email": "son@ogr.balikesir.edu.tr"}, HTTP_X_REAL_IP="10.0.0.9"
    ).status_code == 429
    settings.ISTEMCI_IP_BASLIGI = "X-Real-IP"
    assert client.post(
        adres, {"email": "son@ogr.balikesir.edu.tr"}, HTTP_X_REAL_IP="10.0.0.9"
    ).status_code == 302


def test_giris_basarisiz_denemede_sinir_dogru_sifre_de_429(client: Client) -> None:
    kisi = Kullanici.objects.create_user(ADRES, SIFRE)
    for _ in range(hesap.EPOSTA_SINIRI):
        yanit = client.post(reverse("giris"), {"username": ADRES, "password": "yanlis"})
        assert yanit.status_code == 200
    yanit = client.post(reverse("giris"), {"username": ADRES, "password": SIFRE})
    assert yanit.status_code == 429 and SESSION_KEY not in client.session
    assert hesap.COK_DENEME in yanit.content.decode()
    # Başarılı giriş sayaç doldurmaz: başka hesap girebilir.
    diger = Kullanici.objects.create_user("diger@ornek.test", SIFRE)
    for _ in range(hesap.EPOSTA_SINIRI + 1):
        client.logout()
        yanit = client.post(reverse("giris"), {"username": diger.email, "password": SIFRE})
        assert yanit.status_code == 302
    assert client.session[SESSION_KEY] == str(diger.pk) != str(kisi.pk)


def test_formlar_csrf_ister(mailoutbox: list[EmailMessage]) -> None:
    istemci = Client(enforce_csrf_checks=True)
    assert istemci.post(reverse("uye_ol"), _veri()).status_code == 403
    assert istemci.post(reverse("sifre_sifirla"), {"email": ADRES}).status_code == 403
    assert not Kullanici.objects.exists() and not mailoutbox


def test_baglantilar_ve_aydinlatma_girissiz(client: Client) -> None:
    giris = client.get(reverse("giris")).content.decode()
    assert f'href="{reverse("sifre_sifirla")}"' in giris
    assert f'href="{reverse("uye_ol")}"' in giris
    uye = client.get(reverse("uye_ol")).content.decode()
    assert uye.count("<h1") == 1 and f'href="{reverse("aydinlatma_metni")}"' in uye
    assert client.get(reverse("aydinlatma_metni")).status_code == 200
    client.force_login(Kullanici.objects.create_user(ADRES))
    assert client.get(reverse("uye_ol")).url == reverse("anasayfa")
    assert f'href="{reverse("uye_ol")}"' not in client.get(reverse("bilgi")).content.decode()


def test_eposta_gonderilemese_de_yanit_ayni(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    def bozuk(*args: object, **kwargs: object) -> None:
        raise OSError("smtp yok")

    monkeypatch.setattr(hesap, "send_mail", bozuk)
    yanit = _uye_ol(client)
    assert (yanit.status_code, yanit.url) == (302, reverse("uye_ol_gonderildi"))
