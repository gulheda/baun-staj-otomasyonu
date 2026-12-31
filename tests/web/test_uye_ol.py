"""W-40: öğrencinin üye olması, e-posta doğrulaması, şifre sıfırlama ve deneme sınırı."""

import re
import time
from datetime import UTC, datetime, timedelta

import pytest
from basvurular import hesap
from basvurular.bildirimler import bekleyen_bildirimi_gonder
from basvurular.models import Bildirim, Kullanici
from django.contrib.auth import SESSION_KEY
from django.core import mail
from django.core.mail import EmailMessage
from django.core.mail.backends.locmem import EmailBackend
from django.test import Client, RequestFactory
from django.urls import reverse
from django.utils import timezone

pytestmark = pytest.mark.django_db

SIFRE = "Kiraz-Bahce-2027"
ADRES = "202313709001@ogr.balikesir.edu.tr"


@pytest.fixture(autouse=True)
def site(settings) -> None:
    settings.SITE_URL = "https://staj.ornek.test/"
    settings.DEFAULT_FROM_EMAIL = "staj@ornek.test"
    settings.OGRENCI_EPOSTA_ALAN_ADLARI = ["ogr.balikesir.edu.tr"]
    settings.ISTEMCI_IP_BASLIGI = ""


class _Kuyruk:
    """W-41 (Ö6): hesap e-postaları kuyruktan gider; okunmadan önce işçi gibi gönderilir."""

    def _liste(self) -> list[EmailMessage]:
        while bekleyen_bildirimi_gonder():
            pass
        return mail.outbox

    def __iter__(self):
        return iter(self._liste())

    def __len__(self) -> int:
        return len(self._liste())

    def __getitem__(self, sira: int) -> EmailMessage:
        return self._liste()[sira]

    def clear(self) -> None:
        self._liste().clear()


@pytest.fixture
def mailoutbox(mailoutbox: list[EmailMessage]) -> _Kuyruk:
    return _Kuyruk()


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

    kayitli = _sayfa(client, _uye_ol(client))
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


def test_kullanilan_ve_bos_numara_icin_yanit_ayni(
    client: Client, mailoutbox: list[EmailMessage]
) -> None:
    # Ö3: etkin hesaptaki numara yanıttan anlaşılmaz; yalnız girilen adrese e-posta gider.
    Kullanici.objects.create_user("eski@ogr.balikesir.edu.tr", ogrenci_no="202313709001")
    kullanilan = _sayfa(client, _uye_ol(client))
    bos = _sayfa(client, _uye_ol(
        client, email="202313709002@ogr.balikesir.edu.tr", ogrenci_no="202313709002"
    ))
    assert kullanilan == bos
    assert not Kullanici.objects.filter(email=ADRES).exists()
    assert [e.to for e in mailoutbox] == [[ADRES], ["202313709002@ogr.balikesir.edu.tr"]]
    assert "açılamadı" in mailoutbox[0].subject and "/uye-ol/dogrula/" not in mailoutbox[0].body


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
    client: Client, monkeypatch: pytest.MonkeyPatch, mailoutbox: _Kuyruk
) -> None:
    def bozuk(*args: object, **kwargs: object) -> None:
        raise OSError("smtp yok")

    monkeypatch.setattr("basvurular.bildirimler.send_mail", bozuk)
    yanit = _uye_ol(client)
    assert (yanit.status_code, yanit.url) == (302, reverse("uye_ol_gonderildi"))
    assert not mailoutbox  # işçi denedi, gönderemedi; istek etkilenmedi
    assert Bildirim.objects.get().hata_metni.startswith("OSError")


class _YavasSMTP(EmailBackend):
    def send_messages(self, mesajlar: list[EmailMessage]) -> int:
        time.sleep(0.4)
        return super().send_messages(mesajlar)


def test_hesap_epostasi_kuyruga_gider_sure_farki_yok(
    client: Client, settings, mailoutbox: _Kuyruk
) -> None:
    """Ö6: SMTP istekte beklenmez; kayıtlı ve kayıtsız adresin yanıt süresi aynı kalır."""
    settings.MAILERS = {"default": {"BACKEND": f"{__name__}._YavasSMTP", "OPTIONS": {}}}
    Kullanici.objects.create_user(ADRES, SIFRE)

    def sure(eposta: str) -> float:
        bas = time.monotonic()
        assert client.post(reverse("sifre_sifirla"), {"email": eposta}).status_code == 302
        return time.monotonic() - bas

    var, yok = sure(ADRES), sure("202313709099@ogr.balikesir.edu.tr")
    assert var - yok < 0.2
    bildirim = Bildirim.objects.get()
    assert bildirim.hesap_epostasi and "/sifre/" in bildirim.metin
    assert [e.to for e in mailoutbox] == [[ADRES]]
    bildirim.refresh_from_db()
    assert bildirim.durum == Bildirim.Durum.GONDERILDI and bildirim.metin == ""


def test_hesap_epostasi_metni_yonetimde_gorunmez(client: Client, settings) -> None:
    yonetici = Kullanici.objects.create_superuser("y@ornek.test", SIFRE)
    bildirim = Bildirim.objects.create(
        alici_eposta=ADRES, konu="k", metin="https://gizli-baglanti", hesap_epostasi=True
    )
    client.force_login(yonetici)
    yanit = client.get(reverse("admin:basvurular_bildirim_change", args=[bildirim.pk]))
    assert yanit.status_code == 200 and ADRES in yanit.text
    assert "gizli-baglanti" not in yanit.text


def test_db_onbelleginde_sinir_penceresi_15_dakika(settings, mailoutbox) -> None:
    # Ö1: DatabaseCache'in incr'i süreyi varsayılan 300 sn'ye döndürüyordu.
    from django.core.management import call_command
    from django.db import connection

    settings.CACHES = {"default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache", "LOCATION": "test_onbellek",
    }}
    call_command("createcachetable", verbosity=0)
    istek = RequestFactory().post("/")
    for _ in range(hesap.EPOSTA_SINIRI):
        hesap.say("giris", istek, ADRES)
    assert hesap.sinirda("giris", istek, ADRES)
    with connection.cursor() as imlec:
        imlec.execute("SELECT expires FROM test_onbellek")
        bitisler = [satir[0] for satir in imlec.fetchall()]
    en_erken = timezone.now() + timedelta(minutes=14)
    assert len(bitisler) == 2
    assert all(
        (b if timezone.is_aware(b) else timezone.make_aware(b, UTC)) > en_erken
        for b in bitisler
    )


def test_sinir_penceresi_uzamaz_ve_bitince_acilir(monkeypatch: pytest.MonkeyPatch) -> None:
    simdi = [1_000_000.0]
    monkeypatch.setattr(hesap.time, "time", lambda: simdi[0])
    istek = RequestFactory().post("/")
    for _ in range(hesap.EPOSTA_SINIRI):
        hesap.say("giris", istek, ADRES)
        simdi[0] += 60
    simdi[0] = 1_000_000.0 + 14 * 60
    assert hesap.sinirda("giris", istek, ADRES)
    simdi[0] = 1_000_000.0 + 15 * 60 + 1
    assert not hesap.sinirda("giris", istek, ADRES)


def test_giris_sinirinda_unicode_yazimi_ayni_sayac(client: Client) -> None:
    # Ö2: tam genişlik "ａ" giriş formunda NFKC ile "a" olur; sayaç da aynı olmalı.
    Kullanici.objects.create_user("ali@ogr.balikesir.edu.tr", SIFRE)
    for _ in range(hesap.EPOSTA_SINIRI):
        client.post(reverse("giris"), {"username": "ali@ogr.balikesir.edu.tr", "password": "x"})
    for yazim in ("ａli@ogr.balikesir.edu.tr", " ALI@ogr.balikesir.edu.tr "):
        yanit = client.post(reverse("giris"), {"username": yazim, "password": SIFRE})
        assert yanit.status_code == 429, yazim
    assert SESSION_KEY not in client.session


def test_etkinlestirme_yeniden_kayit_yarisinda_saldirgan_sifresiyle_acilmaz(
    client: Client, mailoutbox: list[EmailMessage], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Ö4: şifre denetimiyle kayıt arasına yeniden kayıt girerse hesap açılmamalı.
    _uye_ol(client)
    yol = _baglanti(mailoutbox[0])
    gercek = hesap._bekleyen_hesap
    saldiri = "Saldirgan-Sifre-7733"

    def araya_gir(uidb64: str, kilitli: bool = False):
        bulunan = gercek(uidb64, kilitli=kilitli) if kilitli else gercek(uidb64)
        if not kilitli and not getattr(araya_gir, "oldu", False):
            araya_gir.oldu = True
            hesap._kaydet({**_veri(sifre=saldiri, sifre_tekrar=saldiri)})
        return bulunan

    monkeypatch.setattr(hesap, "_bekleyen_hesap", araya_gir)
    yanit = client.post(yol, {"sifre": SIFRE})
    kisi = Kullanici.objects.get(email=ADRES)
    assert yanit.status_code == 400 and not kisi.is_active
    assert SESSION_KEY not in client.session


def test_bir_kez_etkinlesmis_hesap_kayitla_yeniden_acilmaz(
    client: Client, mailoutbox: list[EmailMessage]
) -> None:
    # Ö5: bekleyen hesabı yönetici elle açıp sonra kapatırsa üye olma onu geri açamaz.
    _uye_ol(client)
    kisi = Kullanici.objects.get(email=ADRES)
    kisi.is_active = True
    kisi.save()
    kisi.refresh_from_db()
    assert not kisi.dogrulama_bekliyor
    kisi.is_active = False
    kisi.save(update_fields=["is_active"])
    mailoutbox.clear()

    assert _uye_ol(client).url == reverse("uye_ol_gonderildi")
    kisi.refresh_from_db()
    assert not kisi.is_active and not kisi.dogrulama_bekliyor and not mailoutbox


def test_yonetici_bekleyen_hesabi_gorur_ve_kapatinca_bayrak_duser(
    client: Client, mailoutbox: list[EmailMessage]
) -> None:
    from basvurular.admin import KullaniciAdmin
    from django.contrib import admin

    yonetici = Kullanici.objects.create_superuser("yonetici@ornek.test", SIFRE)
    client.force_login(yonetici)
    _uye_ol(Client())
    kisi = Kullanici.objects.get(email=ADRES)
    sayfa = client.get(reverse("admin:basvurular_kullanici_change", args=[kisi.pk]))
    assert 'name="dogrulama_bekliyor"' in sayfa.content.decode()

    # Yönetici is_active'i kapatarak kaydederse bayrak da düşer (save'i atlayan eski veri dahil).
    Kullanici.objects.filter(pk=kisi.pk).update(is_active=True)

    class Form:
        changed_data = ["is_active"]

    istek = RequestFactory().post("/")
    istek.user = yonetici
    kisi.is_active = False
    KullaniciAdmin(Kullanici, admin.site).save_model(istek, kisi, Form(), True)
    kisi.refresh_from_db()
    assert not kisi.is_active and not kisi.dogrulama_bekliyor


def test_epostaya_kullanicinin_yazdigi_metin_girmez(
    client: Client, mailoutbox: list[EmailMessage]
) -> None:
    # Ö6: okul göndericisinden kurbana oltalama metni gidemez.
    _uye_ol(client, ad_soyad="Hesabin kapatilacak http://kotu.example/giris")
    Kullanici.objects.create_user(
        "202313709002@ogr.balikesir.edu.tr", SIFRE, first_name="http://kotu.example/x"
    )
    client.post(reverse("sifre_sifirla"), {"email": "202313709002@ogr.balikesir.edu.tr"})
    assert len(mailoutbox) == 2
    assert all("kotu" not in e.body and "kotu" not in e.subject for e in mailoutbox)


def test_kayitli_adreste_de_sifre_ozeti_hesaplanir(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    # K1: kayıtlı/kapalı adres dalı da şifre özetini hesaplar; süre farkı küçülür.
    Kullanici.objects.create_user(ADRES, SIFRE, ogrenci_no="202313709001")
    cagrilar = []
    monkeypatch.setattr(hesap, "make_password", lambda s: cagrilar.append(s))
    _uye_ol(client)
    assert cagrilar == [SIFRE]


def test_ipv6_ayni_64_agi_ayni_sayac(client: Client, settings) -> None:
    # K2: IPv6'da /64 içinde adres değiştirerek sınır aşılmaz.
    settings.ISTEMCI_IP_BASLIGI = "X-Real-IP"
    adres = reverse("sifre_sifirla")
    for sira in range(hesap.IP_SINIRI):
        ip = f"2001:db8::{sira + 1}"
        client.post(adres, {"email": f"k{sira}@ogr.balikesir.edu.tr"}, HTTP_X_REAL_IP=ip)
    yanit = client.post(
        adres, {"email": "son@ogr.balikesir.edu.tr"}, HTTP_X_REAL_IP="2001:db8::ffff:1"
    )
    assert yanit.status_code == 429
    assert client.post(
        adres, {"email": "son@ogr.balikesir.edu.tr"}, HTTP_X_REAL_IP="2001:db8:1::1"
    ).status_code == 302


def test_yonetim_girisi_de_sinirli(client: Client) -> None:
    # K4: /admin/login/ kaba kuvvete açık kalmasın.
    Kullanici.objects.create_superuser("yonetici@ornek.test", SIFRE)
    adres = reverse("admin:login")
    for _ in range(hesap.EPOSTA_SINIRI):
        yanit = client.post(adres, {"username": "yonetici@ornek.test", "password": "x"})
        assert yanit.status_code == 200
    yanit = client.post(adres, {"username": "yonetici@ornek.test", "password": SIFRE})
    assert yanit.status_code == 429 and SESSION_KEY not in client.session


def test_numarali_adreste_numara_adresle_ayni_olmali(
    client: Client, mailoutbox: list[EmailMessage]
) -> None:
    # K5: başkasının numarasıyla kayıt açıp onun üyeliğini engellemek zorlaşır.
    yanit = _uye_ol(client, ogrenci_no="202313709099")
    assert yanit.status_code == 400 and "ogrenci_no" in yanit.context["form"].errors
    assert _uye_ol(
        client, email="deniz.kaya@ogr.balikesir.edu.tr", ogrenci_no="202313709099"
    ).status_code == 302


def test_aydinlatma_uyelik_verilerini_anar(client: Client) -> None:
    # K6
    metin = client.get(reverse("aydinlatma_metni")).content.decode()
    assert "ad soyad, öğrenci numarası ve okul e-posta adresin" in metin


def test_belirtecler_birbirinin_yolunda_gecmez(
    client: Client, mailoutbox: list[EmailMessage]
) -> None:
    # K7: doğrulama belirteci şifre yenilemede, sıfırlama belirteci doğrulamada geçersiz.
    _uye_ol(client)
    dogrula = _baglanti(mailoutbox[0])
    uid, belirtec = dogrula.strip("/").split("/")[-2:]
    assert not client.get(f"/sifre/{uid}/{belirtec}/", follow=True).context["validlink"]

    kisi = Kullanici.objects.create_user("202313709002@ogr.balikesir.edu.tr", SIFRE)
    client.post(reverse("sifre_sifirla"), {"email": kisi.email})
    uid2, belirtec2 = _baglanti(mailoutbox[1]).strip("/").split("/")[-2:]
    kisi.is_active, kisi.dogrulama_bekliyor = False, True
    Kullanici.objects.filter(pk=kisi.pk).update(is_active=False, dogrulama_bekliyor=True)
    assert client.get(f"/uye-ol/dogrula/{uid2}/{belirtec2}/").status_code == 400


def test_sifirlama_baglantisi_suresi_dolunca_gecersiz(
    client: Client, mailoutbox: list[EmailMessage], monkeypatch: pytest.MonkeyPatch, settings
) -> None:
    from django.contrib.auth.tokens import default_token_generator

    Kullanici.objects.create_user(ADRES, SIFRE)
    client.post(reverse("sifre_sifirla"), {"email": ADRES})
    sonra = datetime.now() + timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT + 60)
    monkeypatch.setattr(default_token_generator, "_now", lambda: sonra)
    assert not client.get(_baglanti(mailoutbox[0]), follow=True).context["validlink"]


def test_pasif_ve_bekleyen_hesaba_sifirlama_epostasi_gitmez(
    client: Client, mailoutbox: list[EmailMessage]
) -> None:
    _uye_ol(client)  # bekleyen
    mailoutbox.clear()
    Kullanici.objects.create_user("kapali@ogr.balikesir.edu.tr", SIFRE, is_active=False)
    for adres in (ADRES, "kapali@ogr.balikesir.edu.tr"):
        assert client.post(reverse("sifre_sifirla"), {"email": adres}).status_code == 302
    assert not mailoutbox
