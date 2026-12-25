from datetime import timedelta
from random import Random
from smtplib import SMTPException
from unittest.mock import Mock

import pytest
from basvurular import bildirimler
from basvurular.models import Basvuru, Bildirim, Ek1Formu, Kullanici, OtomatikIslem
from django.core.mail import EmailMessage
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from pytest_django.fixtures import DjangoCaptureOnCommitCallbacks

from staj_denetim.sentetik.uretici import _kimlik_numarasi

pytestmark = pytest.mark.django_db
Durum = Basvuru.Durum
ON_KONTROL = OtomatikIslem.ON_KONTROL
IS_AKISI = OtomatikIslem.IS_AKISI


def _basvuru(ogrenci: Kullanici, durum: Durum) -> Basvuru:
    return Basvuru.objects.create(
        ogrenci=ogrenci, staj_turu=Basvuru.StajTuru.ZORUNLU_1, durum=durum
    )


@pytest.mark.parametrize(
    ("kaynak", "metod", "hedef", "aktor", "bildirim_bekleniyor"),
    [
        (Durum.TASLAK, "gonder", Durum.ON_KONTROLDE, "ogrenci", False),
        (Durum.ON_KONTROLDE, "on_kontrol_duzeltme", Durum.DUZELTME_BEKLIYOR, ON_KONTROL, True),
        (Durum.ON_KONTROLDE, "on_kontrol_temiz", Durum.INCELEMEDE, ON_KONTROL, True),
        (Durum.DUZELTME_BEKLIYOR, "yeniden_gonder", Durum.ON_KONTROLDE, "ogrenci", False),
        (Durum.DUZELTME_BEKLIYOR, "incelemeye_al", Durum.INCELEMEDE, "komisyon", True),
        (Durum.INCELEMEDE, "duzeltme_iste", Durum.DUZELTME_BEKLIYOR, "komisyon", True),
        (Durum.INCELEMEDE, "onayla", Durum.ONAYLANDI, "komisyon", True),
        (Durum.ONAYLANDI, "buroya_gonder", Durum.BUROYA_GONDERILDI, "komisyon", True),
        (
            Durum.BUROYA_GONDERILDI,
            "kabul_belgesi_yuklendi",
            Durum.KABUL_BELGESI_YUKLENDI,
            "ogrenci",
            False,
        ),
        (Durum.KABUL_BELGESI_YUKLENDI, "staji_baslat", Durum.STAJDA, IS_AKISI, False),
        (Durum.STAJDA, "defter_yukle", Durum.DEFTER_YUKLENDI, "ogrenci", False),
        (Durum.DEFTER_YUKLENDI, "defter_duzeltme_iste", Durum.DEFTER_DUZELTME, "komisyon", True),
        (Durum.DEFTER_DUZELTME, "defteri_yeniden_yukle", Durum.DEFTER_YUKLENDI, "ogrenci", False),
        (Durum.DEFTER_YUKLENDI, "defteri_onayla", Durum.SICIL_YUKLENDI, "komisyon", False),
        (Durum.SICIL_YUKLENDI, "tamamla", Durum.TAMAMLANDI, "komisyon", True),
        (Durum.TAMAMLANDI, "aktar", Durum.AKTARILDI, "komisyon", False),
    ],
)
def test_gecise_gore_her_aliciya_bir_eposta(
    ogrenci: Kullanici,
    komisyon: Kullanici,
    mailoutbox: list[EmailMessage],
    request: pytest.FixtureRequest,
    settings,
    kaynak: Durum,
    metod: str,
    hedef: Durum,
    aktor: str | OtomatikIslem,
    bildirim_bekleniyor: bool,
) -> None:
    settings.SITE_URL = "https://staj.ornek.test/"
    settings.DEFAULT_FROM_EMAIL = "staj@ornek.test"
    ogrenci.bildirim_al = False
    ogrenci.save(update_fields=["bildirim_al"])
    alicilar = {}
    if bildirim_bekleniyor:
        alicilar[ogrenci.email] = "basvuru_ayrinti"
    if hedef == Durum.INCELEMEDE:
        ikinci = Kullanici.objects.create_user("ikinci@ornek.test", rol=Kullanici.Rol.KOMISYON)
        Kullanici.objects.create_user(
            "kapali@ornek.test", rol=Kullanici.Rol.KOMISYON, bildirim_al=False
        )
        Kullanici.objects.create_superuser("yonetici@ornek.test")
        alicilar.update(
            {komisyon.email: "komisyon_basvuru_ayrinti", ikinci.email: "komisyon_basvuru_ayrinti"}
        )
    basvuru = _basvuru(ogrenci, kaynak)
    yapan = request.getfixturevalue(aktor) if isinstance(aktor, str) else aktor
    if metod == "tamamla":
        basvuru.sicil_fisini_isaretle(komisyon)
    getattr(basvuru, metod)(yapan)
    basvuru.save(update_fields=["durum"])
    basvuru.save(update_fields=["guncelleme"])
    assert basvuru.bildirimler.count() == len(alicilar)
    assert not mailoutbox

    call_command("denetim_iscisi", "--bir-kez")
    call_command("denetim_iscisi", "--bir-kez")

    assert sorted(eposta.to for eposta in mailoutbox) == [[adres] for adres in sorted(alicilar)]
    assert list(
        basvuru.bildirimler.values_list("kaynak_durum", "hedef_durum", "durum", "deneme_sayisi")
    ) == [(kaynak, hedef, Bildirim.Durum.GONDERILDI, 1)] * len(alicilar)
    for eposta in mailoutbox:
        yol = reverse(alicilar[eposta.to[0]], args=[basvuru.pk])
        assert f"https://staj.ornek.test{yol}" in eposta.body
        assert hedef.label in eposta.body
        assert eposta.from_email == settings.DEFAULT_FROM_EMAIL
        assert not eposta.attachments
    if hedef == Durum.INCELEMEDE:
        ogrenci_epostasi = next(eposta for eposta in mailoutbox if eposta.to == [ogrenci.email])
        assert ogrenci_epostasi.subject == "Başvurunuz komisyona ulaştı"


def test_geri_alinan_gecis_bildirim_uretmez(
    ogrenci: Kullanici,
    komisyon: Kullanici,
) -> None:
    basvuru = _basvuru(ogrenci, Durum.INCELEMEDE)
    with transaction.atomic():
        basvuru.onayla(komisyon)
        basvuru.save()
        assert basvuru.bildirimler.exists()
        transaction.set_rollback(True)

    basvuru.refresh_from_db()
    assert basvuru.durum == Durum.INCELEMEDE
    assert not basvuru.bildirimler.exists()


def test_bildirim_kaydi_hatasinda_gecis_geri_alinir(
    ogrenci: Kullanici,
    komisyon: Kullanici,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    basvuru = _basvuru(ogrenci, Durum.INCELEMEDE)
    gecmis_sayisi = basvuru.history.count()
    bildirim_sorgusu = Bildirim.objects.all()
    monkeypatch.setattr(
        bildirim_sorgusu, "bulk_create", Mock(side_effect=IntegrityError("Bildirim kaydedilemedi"))
    )
    monkeypatch.setattr(Bildirim.objects, "using", Mock(return_value=bildirim_sorgusu))

    basvuru.onayla(komisyon)
    with pytest.raises(IntegrityError, match="Bildirim kaydedilemedi"):
        basvuru.save()

    basvuru.refresh_from_db()
    assert basvuru.durum == Durum.INCELEMEDE
    assert basvuru.history.count() == gecmis_sayisi
    assert not basvuru.bildirimler.exists()


@pytest.mark.parametrize(
    ("alan", "deger"), [("bildirim_al", False), ("rol", Kullanici.Rol.OGRENCI)]
)
def test_isci_uygunlugunu_yitiren_komisyon_alicisina_gondermez(
    ogrenci: Kullanici,
    komisyon: Kullanici,
    mailoutbox: list[EmailMessage],
    alan: str,
    deger: bool | Kullanici.Rol,
) -> None:
    basvuru = _basvuru(ogrenci, Durum.ON_KONTROLDE)
    basvuru.on_kontrol_temiz(ON_KONTROL)
    basvuru.save()
    bildirim = basvuru.bildirimler.get(alici_eposta=komisyon.email, durum=Bildirim.Durum.BEKLIYOR)

    setattr(komisyon, alan, deger)
    komisyon.save(update_fields=[alan])
    call_command("denetim_iscisi", "--bir-kez")

    bildirim.refresh_from_db()
    assert bildirim.durum == Bildirim.Durum.IPTAL
    assert bildirim.alinma_zamani is None
    assert bildirim.gonderilme_zamani is None
    assert [eposta.to for eposta in mailoutbox] == [[ogrenci.email]]


def test_gonderim_uc_deneme_sonra_hata_verir_ve_admin_yeniden_kuyruklar(
    client: Client,
    ogrenci: Kullanici,
    komisyon: Kullanici,
    mailoutbox: list[EmailMessage],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    basvuru = _basvuru(ogrenci, Durum.INCELEMEDE)
    basvuru.onayla(komisyon)
    basvuru.save()
    bildirim = basvuru.bildirimler.get()
    with monkeypatch.context() as sahte:
        smtp_hatasi = Mock(side_effect=SMTPException("Gönderim başarısız"))
        sahte.setattr(bildirimler, "send_mail", smtp_hatasi)
        for sayi in range(1, 4):
            assert bildirimler.bekleyen_bildirimi_gonder()
            bildirim.refresh_from_db()
            assert bildirim.deneme_sayisi == sayi
            assert bildirim.durum == (Bildirim.Durum.HATA if sayi == 3 else Bildirim.Durum.BEKLIYOR)
            assert "Gönderim başarısız" in bildirim.hata_metni
        call_command("denetim_iscisi", "--bir-kez")
        assert smtp_hatasi.call_count == 3
    basvuru.refresh_from_db()
    assert basvuru.durum == Durum.ONAYLANDI

    basvuru.buroya_gonder(komisyon)
    basvuru.save()
    bekleyen = basvuru.bildirimler.get(durum=Bildirim.Durum.BEKLIYOR)
    bekleyen.deneme_sayisi = 1
    bekleyen.save(update_fields=["deneme_sayisi"])
    client.force_login(Kullanici.objects.create_superuser("yonetici@ornek.test"))
    ayrinti = reverse("admin:basvurular_bildirim_change", args=[bildirim.pk])
    assert client.get(ayrinti).status_code == 200
    assert client.post(ayrinti, {"konu": "Değiştirilmiş konu"}).status_code == 403
    assert (
        client.post(
            reverse("admin:basvurular_bildirim_changelist"),
            {
                "action": "yeniden_kuyruga_al",
                "_selected_action": [bildirim.pk, bekleyen.pk],
            },
        ).status_code
        == 302
    )
    bildirim.refresh_from_db()
    bekleyen.refresh_from_db()
    assert bildirim.durum == bekleyen.durum == Bildirim.Durum.BEKLIYOR
    assert bildirim.deneme_sayisi == 0 and not bildirim.hata_metni
    assert bekleyen.deneme_sayisi == 1
    assert bildirim.konu == "Başvurunuz onaylandı"
    call_command("denetim_iscisi", "--bir-kez")
    bildirim.refresh_from_db()
    assert bildirim.durum == Bildirim.Durum.GONDERILDI
    assert bildirim.gonderilme_zamani is not None
    assert len(mailoutbox) == 2


def test_isci_alinmis_bildirimi_yalniz_zaman_asimindan_sonra_tekrar_alir(
    ogrenci: Kullanici,
    komisyon: Kullanici,
) -> None:
    basvuru = _basvuru(ogrenci, Durum.INCELEMEDE)
    basvuru.onayla(komisyon)
    basvuru.save()
    ilk = bildirimler._bekleyen_bildirimi_al()
    assert ilk is not None and ilk.deneme_sayisi == 1
    assert bildirimler._bekleyen_bildirimi_al() is None
    zaman_asimi = timezone.now() - timedelta(hours=1)
    basvuru.bildirimler.update(alinma_zamani=zaman_asimi)
    ikinci = bildirimler._bekleyen_bildirimi_al()
    assert ikinci is not None and ikinci.pk == ilk.pk and ikinci.deneme_sayisi == 2
    basvuru.bildirimler.update(alinma_zamani=zaman_asimi, deneme_sayisi=3)
    assert bildirimler._bekleyen_bildirimi_al() is None
    ilk.refresh_from_db()
    assert ilk.durum == Bildirim.Durum.HATA


def test_hoca_notu_duz_metin_gider_ve_numaralar_gizlenir(
    client: Client,
    ogrenci: Kullanici,
    komisyon: Kullanici,
    mailoutbox: list[EmailMessage],
    django_capture_on_commit_callbacks: DjangoCaptureOnCommitCallbacks,
) -> None:
    basvuru = _basvuru(ogrenci, Durum.INCELEMEDE)
    tc = _kimlik_numarasi(Random(57), yabanci=False, onuncu_hane_bozuk=False)
    telefon = "0532 123 45 67"
    firma_telefonu = "+90\u00a0(532) 765-43-21"
    Ek1Formu.objects.create(
        basvuru=basvuru,
        ad_soyad="Ayşe Yılmaz",
        calisan_sayisi=5,
        muhendis_sayisi=1,
        tc_kimlik=tc,
        telefon=telefon,
        firma_telefonu=firma_telefonu,
    )
    client.force_login(komisyon)
    adres = reverse("komisyon_basvuru_ayrinti", args=[basvuru.pk])
    surum = client.get(adres).context["form"].initial["surum"]
    not_metni = "Kaşe & imza alanlarını tamamlayın."
    with django_capture_on_commit_callbacks(execute=True):
        yanit = client.post(
            adres,
            {
                "islem": "duzeltme_iste",
                "surum": surum,
                "duzeltme_notu": f"{not_metni}\n{tc}\n{telefon} / {firma_telefonu}",
            },
        )
    assert yanit.status_code == 302
    basvuru.refresh_from_db()
    assert basvuru.durum == Durum.DUZELTME_BEKLIYOR
    assert not mailoutbox

    defter = _basvuru(ogrenci, Durum.DEFTER_YUKLENDI)
    with django_capture_on_commit_callbacks(execute=True):
        defter.defter_duzeltme_iste(komisyon, not_metni="Defterin ilk sayfasını yeniden yükleyin.")
        defter.save()
    call_command("denetim_iscisi", "--bir-kez")
    ilk, ikinci = mailoutbox
    assert "Ayşe Yılmaz" in ilk.body
    assert not_metni in ilk.body
    assert ilk.body.count("[numara gizlendi]") == 3
    assert "Defterin ilk sayfasını yeniden yükleyin." in ikinci.body
    for eposta in mailoutbox:
        assert eposta.content_subtype == "plain"
        assert all(deger not in eposta.body for deger in (tc, telefon, firma_telefonu))


def test_komisyon_yalniz_kendi_bildirim_tercihini_adminde_degistirir(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    adres = reverse("admin:basvurular_bildirim_tercihi")
    client.force_login(ogrenci)
    assert client.post(adres).status_code == 302
    ogrenci.refresh_from_db()
    assert ogrenci.bildirim_al

    client.force_login(komisyon)
    assert adres in client.get(reverse("komisyon")).content.decode()
    assert client.get(adres).status_code == 200
    assert client.post(adres, {"id": ogrenci.pk, "rol": Kullanici.Rol.YONETICI}).url == adres
    ogrenci.refresh_from_db()
    komisyon.refresh_from_db()
    assert ogrenci.bildirim_al
    assert not komisyon.bildirim_al
    assert komisyon.rol == Kullanici.Rol.KOMISYON
