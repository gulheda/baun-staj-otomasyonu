from datetime import date
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from random import Random
from unittest.mock import Mock

import pytest
from basvurular import belgeler, denetim
from basvurular.models import Basvuru, Belge, DenetimIsi, Ek1Formu, Kullanici, MaddeSonucu
from config import settings as ayarlar
from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import connection
from django.test import Client
from django.urls import reverse
from django.views.debug import SafeExceptionReporterFilter
from docx import Document
from test_basvuru_belgeleri import PDF, _yukle

from staj_denetim import takvim
from staj_denetim.sentetik.uretici import _kimlik_numarasi
from staj_denetim.sonuc import Karar

pytestmark = pytest.mark.django_db
_ONAY = {"aydinlatma_okundu": "on"}
_KIMLIK = _kimlik_numarasi(Random(42), yabanci=False, onuncu_hane_bozuk=False)
_GIRDI = {
    "ogrenci_no": "202313709045",
    "ad_soyad": "Ayşe Yılmaz",
    "tc_kimlik": _KIMLIK,
    "uyruk": "T.C.",
    "eposta": "ogrenci@ornek.test",
    "telefon": "0532 123 45 67",
    "firma_adi": "Örnek Firma",
    "faaliyet_alani": "Yazılım geliştirme",
    "firma_telefonu": "444 1 234",
    "firma_epostasi": "firma@ornek.test",
    "calisan_sayisi": "35",
    "muhendis_sayisi": "2",
    "muhendis_alanlari": ["Bilgisayar", "Yazılım"],
    "yurt_disi": "H",
    "baslangic": "2026-08-03",
    "bitis": "2026-08-28",
    # K-38: "E" olsaydı cumartesiler de sayılırdı; 03.08–28.08 hafta içi 20 iş günü.
    "cumartesi": "H",
    "ucret": "H",
    "yetkili_ad_soyad": "Deniz Örnek",
    "yetkili_unvan": "Proje Sorumlusu",
    "yetkili_eposta": "yetkili@ornek.test",
    "yetkili_telefon": "10116",
}


@pytest.fixture
def basvuru(
    client: Client, ogrenci: Kullanici, settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Basvuru:
    settings.MEDIA_ROOT = tmp_path
    monkeypatch.setattr(denetim, "_istemciyi_olustur", lambda: pytest.fail("Model çağrıldı"))
    monkeypatch.setattr(denetim, "pdf_donustur", Mock(return_value=PDF))
    client.force_login(ogrenci)
    yanit = client.post(reverse("basvuru_yeni"), {"staj_turu": Basvuru.StajTuru.ZORUNLU_1})
    kayit = Basvuru.objects.get(ogrenci=ogrenci)
    assert yanit.url == reverse("ek1_formu", args=[kayit.pk])
    return kayit


def _olustur(client: Client, basvuru: Basvuru, *, kimlik: str = _KIMLIK) -> Belge:
    url = reverse("ek1_formu", args=[basvuru.pk])
    assert client.post(url, _GIRDI | {"islem": "olustur", "tc_kimlik": kimlik}).status_code == 302
    call_command("denetim_iscisi", "--bir-kez")
    return basvuru.belgeler.get(tur=Belge.Tur.EK1_URETILEN, etkin=True)


def _imzali_yukle(client: Client, basvuru: Basvuru) -> Belge:
    yanit = _yukle(client, basvuru, Belge.Tur.EK1_IMZALI, "imzali.pdf", PDF)
    assert yanit.status_code == 302
    return basvuru.belgeler.get(tur=Belge.Tur.EK1_IMZALI, etkin=True)


def test_form_kontrolu_ve_uretim_isi(client: Client, basvuru: Basvuru, settings) -> None:
    assert settings.ON_KONTROL_MODEL is False
    assert "firma_adi" not in client.get(reverse("basvuru_yeni")).context["form"].fields
    adres = reverse("ek1_formu", args=[basvuru.pk])
    basvuru.firma_adi = "Taslak Firma"
    basvuru.baslangic_tarihi = date(2026, 8, 3)
    basvuru.bitis_tarihi = date(2026, 8, 28)
    basvuru.save()
    sayfa = client.get(adres).content.decode()
    assert "Taslak Firma" in sayfa and "2026-08-03" in sayfa and "2026-08-28" in sayfa
    assert sayfa.count('type="date"') == 2
    # 5 evet/hayır sorusu (W-33: kamu kurumu, K-38: devlet katkısı eklendi)
    assert sayfa.count('type="radio"') == 10
    assert sayfa.count('type="checkbox"') == 3  # K-39: başka dal seçeneği

    yanit = client.post(adres, _GIRDI | {"islem": "kontrol"})
    assert not yanit.context["form"].errors
    assert yanit.context["kaydedildi"]
    assert "EK-1'i oluştur" in yanit.content.decode()
    maddeler = {m.madde: m for m in yanit.context["maddeler"]}
    assert list(maddeler) == [*range(23), 25, 26]
    assert all(m.karar == Karar.DOGRU for n, m in maddeler.items() if n not in range(19, 23))
    assert maddeler[26].kanit["cumartesi_sayilir"] is False
    for no in (0, 9, 10, 25):
        assert maddeler[no].gerekce == "Sistem tarafından sağlandı"
    basvuru.refresh_from_db()
    assert basvuru.firma_adi == basvuru.ek1_formu.firma_adi == _GIRDI["firma_adi"]
    assert basvuru.baslangic_tarihi == basvuru.ek1_formu.baslangic
    assert basvuru.bitis_tarihi == basvuru.ek1_formu.bitis
    assert not DenetimIsi.objects.exists()
    for _ in range(2):
        assert client.post(adres, _GIRDI | {"islem": "olustur"}).status_code == 302
    denetim.pdf_donustur.assert_not_called()
    is_ = DenetimIsi.objects.get()
    assert is_.tur == DenetimIsi.Tur.EK1_URETIM and is_.durum == DenetimIsi.Durum.BEKLIYOR
    ayrinti = reverse("basvuru_ayrinti", args=[basvuru.pk])
    assert "Hazır olunca sayfa kendiliğinden yenilenir" in client.get(ayrinti).content.decode()
    call_command("denetim_iscisi", "--bir-kez")
    is_.refresh_from_db()
    assert is_.durum == DenetimIsi.Durum.BITTI
    denetim.pdf_donustur.assert_called_once()
    belge = is_.belge
    assert belge.tur == Belge.Tur.EK1_URETILEN and belge.ozgun_ad == "EK-1.pdf"
    assert belge.sha256 == sha256(PDF).hexdigest()
    yanit = client.get(reverse("belge_indir", args=[belge.pk]))
    assert yanit["Content-Type"] == "application/pdf"
    assert b"".join(yanit.streaming_content) == PDF
    assert "Excel" not in client.get(ayrinti).content.decode()


@pytest.mark.parametrize("kimlik", [_KIMLIK, f"{_KIMLIK} / T.C."])
def test_donusturucu_yoksa_bos_onayli_docx_indirilir(
    client: Client, basvuru: Basvuru, kimlik: str
) -> None:
    denetim.pdf_donustur.return_value = None
    belge = _olustur(client, basvuru, kimlik=kimlik)
    assert (
        "DOCX olarak indirin"
        in client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).content.decode()
    )
    yanit = client.get(reverse("belge_indir", args=[belge.pk]))
    assert "wordprocessingml" in yanit["Content-Type"]
    icerik = b"".join(yanit.streaming_content)
    assert belge.sha256 == sha256(icerik).hexdigest()
    docx = Document(BytesIO(icerik))
    ogrenci, firma, yetkili, onay = docx.tables
    assert ogrenci.cell(0, 1).text == f"{_KIMLIK} / T.C."
    assert ogrenci.cell(1, 1).text == _GIRDI["ad_soyad"]
    assert ogrenci.cell(3, 1).text == _GIRDI["ogrenci_no"]
    assert ogrenci.cell(3, 3).text == "ogrenci@ornek.test / 0532 123 45 67"
    assert firma.cell(0, 1).text == _GIRDI["firma_adi"]
    assert [firma.cell(i, 1).text for i in (1, 2, 4, 5, 6)] == [
        "Yazılım geliştirme",
        "444 1 234",
        "firma@ornek.test",
        "35",
        "2 (Bilgisayar, Yazılım)",
    ]
    assert [firma.cell(i, 3).text for i in (0, 1, 2, 3, 5, 6)] == [
        "H",
        "03.08.2026",
        "28.08.2026",
        "20 gün",
        "H",
        "H",
    ]
    assert [yetkili.cell(i, 1).text for i in range(4)] == [
        "Deniz Örnek",
        "Proje Sorumlusu",
        "yetkili@ornek.test",
        "10116",
    ]
    assert yetkili.cell(1, 2).text.strip() == "İmza / Kaşe"
    assert onay.cell(1, 0).paragraphs[-1].text.split() == ["Tarih:", "İmza:"]
    assert not docx.element.xpath("//w:drawing")
    baslik = docx.sections[0].header.tables[0]
    assert [baslik.cell(i, 4).text for i in range(5)] == [
        "KDYS.FR.0296",
        "19.03.2025",
        "08.07.2026",
        "01",
        "1/1",
    ]


@pytest.mark.parametrize(
    ("no", "alan", "deger"),
    [
        (1, "ogrenci_no", "201213709045"),
        (2, "ad_soyad", "Ayşe"),
        (3, "tc_kimlik", _KIMLIK[:-1] + str((int(_KIMLIK[-1]) + 1) % 10)),
        (4, "eposta", "ogrenci"),
        (4, "telefon", "444 1 234"),
        (5, "firma_adi", "yok"),
        (6, "faaliyet_alani", ""),
        (7, "firma_telefonu", "612 1400"),
        (8, "firma_epostasi", ""),
        (11, "yurt_disi", ""),
        (12, "bitis", "2026-08-01"),
        (13, "cumartesi", ""),
        (14, "ucret", ""),
        (15, "yetkili_ad_soyad", "123"),
        (16, "yetkili_unvan", "—"),
        (17, "yetkili_eposta", "yetkili@@ornek.test"),
        (18, "yetkili_telefon", "612 1400"),
        (26, "bitis", "2026-08-27"),
    ],
)
def test_kural_hatasi_taslakta_kalir_ve_gonderimi_engeller(
    client: Client, basvuru: Basvuru, no: int, alan: str, deger: str
) -> None:
    adres = reverse("ek1_formu", args=[basvuru.pk])
    yanit = client.post(adres, _GIRDI | {alan: deger, "islem": "olustur"})
    assert yanit.context["kaydedildi"] and Ek1Formu.objects.filter(basvuru=basvuru).exists()
    for sayfa in (yanit, client.get(adres)):
        madde = next(m for m in sayfa.context["maddeler"] if m.madde == no)
        assert madde.karar == Karar.YANLIS
        if no == 8:
            assert "kaşesi yok" not in madde.gerekce
        assert f"Madde {no} — {madde.gerekce}" in sayfa.context["form"][alan].errors
        assert f'id="id_{alan}_error"' in sayfa.content.decode()
        assert "EK-1'i oluştur" not in sayfa.content.decode()
    assert not DenetimIsi.objects.exists()
    red = client.post(reverse("basvuru_gonder", args=[basvuru.pk]), _ONAY)
    assert red.status_code == 400 and "formundaki hataları düzeltin" in red.content.decode()
    basvuru.refresh_from_db()
    assert basvuru.durum == Basvuru.Durum.TASLAK


def test_takvim_eksikse_ek1_uretim_isi_acilmaz(
    client: Client, basvuru: Basvuru, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delitem(takvim._STAJ_PENCERELERI, 2026)
    adres = reverse("ek1_formu", args=[basvuru.pk])
    yanit = client.post(adres, _GIRDI | {"islem": "olustur"})

    assert yanit.status_code == 200 and yanit.context["kaydedildi"]
    for sayfa in (yanit, client.get(adres)):
        madde = next(m for m in sayfa.context["maddeler"] if m.madde == 26)
        assert madde.karar == Karar.BELIRSIZ
        govde = sayfa.content.decode()
        assert "2026 için yaz stajı takvimi bulunamadı. Bölüme bildirin." in govde
        assert "EK-1'i oluştur" not in govde
    assert Ek1Formu.objects.filter(basvuru=basvuru).exists()
    assert not DenetimIsi.objects.exists()


def test_takvim_eksikse_imzali_nushayla_da_gonderilemez(
    client: Client, basvuru: Basvuru, monkeypatch: pytest.MonkeyPatch
) -> None:
    _olustur(client, basvuru)
    _imzali_yukle(client, basvuru)
    monkeypatch.delitem(takvim._STAJ_PENCERELERI, 2026)

    yanit = client.post(reverse("basvuru_gonder", args=[basvuru.pk]), _ONAY)

    assert yanit.status_code == 400
    assert "2026 için yaz stajı takvimi bulunamadı. Bölüme bildirin." in yanit.content.decode()
    basvuru.refresh_from_db()
    assert basvuru.durum == Basvuru.Durum.TASLAK
    assert not MaddeSonucu.objects.exists()


@pytest.mark.parametrize(
    ("alan", "deger"),
    [
        ("calisan_sayisi", "0"),
        ("calisan_sayisi", "2.5"),
        ("muhendis_sayisi", "0"),
        ("muhendis_alanlari", []),
        ("muhendis_alanlari", ["Makine"]),
    ],
)
def test_sayi_ve_alan_dogrulamasi(
    client: Client, basvuru: Basvuru, alan: str, deger: str | list[str]
) -> None:
    yanit = client.post(
        reverse("ek1_formu", args=[basvuru.pk]), _GIRDI | {alan: deger, "islem": "olustur"}
    )
    assert yanit.context["form"][alan].errors
    assert not Ek1Formu.objects.exists() and not DenetimIsi.objects.exists()


def test_kimlik_sifreli_ve_adminde_maskeli(client: Client, basvuru: Basvuru, settings) -> None:
    adres = reverse("ek1_formu", args=[basvuru.pk])
    client.post(adres, _GIRDI)
    kayit = Ek1Formu.objects.get(basvuru=basvuru)
    with connection.cursor() as imlec:
        imlec.execute("SELECT tc_kimlik FROM basvurular_ek1formu WHERE id = %s", [kayit.pk])
        sifreli = imlec.fetchone()[0]
    assert _KIMLIK not in sifreli
    assert Fernet(settings.TC_KIMLIK_KEY).decrypt(sifreli).decode() == kayit.tc_kimlik
    assert kayit.tc_kimlik == _KIMLIK
    assert "no-store" in client.get(adres)["Cache-Control"]
    client.force_login(Kullanici.objects.create_superuser("yonetici@ornek.test"))
    for url in (
        reverse("admin:basvurular_ek1formu_changelist"),
        reverse("admin:basvurular_ek1formu_change", args=[kayit.pk]),
    ):
        sayfa = client.get(url).content.decode()
        assert _KIMLIK not in sayfa
        assert f"{_KIMLIK[:3]}******{_KIMLIK[-2:]}" in sayfa


def test_debug_hata_raporu_kimlik_anahtarini_maskeler(settings) -> None:
    settings.DEBUG = True
    filtre = SafeExceptionReporterFilter()

    guvenli_ayarlar = filtre.get_safe_settings()

    assert guvenli_ayarlar["TC_KIMLIK_KEY"] == filtre.cleansed_substitute
    assert settings.TC_KIMLIK_KEY not in guvenli_ayarlar.values()


def test_anahtar_gereksinimi_ve_gelistirme_anahtari(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(ayarlar, "DEBUG", False)
    monkeypatch.setattr(ayarlar, "BASE_DIR", tmp_path)
    monkeypatch.delenv("TC_KIMLIK_ANAHTARI", raising=False)
    with pytest.raises(ImproperlyConfigured, match="TC_KIMLIK_ANAHTARI"):
        ayarlar._kimlik_anahtari()
    monkeypatch.setattr(ayarlar, "DEBUG", True)
    with pytest.warns(RuntimeWarning, match="geliştirme anahtarı"):
        anahtar = ayarlar._kimlik_anahtari()
        assert ayarlar._kimlik_anahtari() == anahtar
    Fernet(anahtar)
    assert (tmp_path / ".env.ek1-dev").stat().st_mode & 0o077 == 0
    monkeypatch.setenv("TC_KIMLIK_ANAHTARI", "geçersiz")
    with pytest.raises(ImproperlyConfigured, match="Fernet"):
        ayarlar._kimlik_anahtari()


@pytest.mark.parametrize("ayar_degisti", [False, True])
def test_imzali_nusha_yalniz_komisyona_gider(
    client: Client,
    basvuru: Basvuru,
    settings,
    ayar_degisti: bool,
    django_capture_on_commit_callbacks,
) -> None:
    gonder = reverse("basvuru_gonder", args=[basvuru.pk])
    assert client.post(gonder, _ONAY).status_code == 400
    assert _yukle(client, basvuru, Belge.Tur.EK1_IMZALI, "a.pdf", PDF).status_code == 400
    _olustur(client, basvuru)
    settings.ON_KONTROL_MODEL = ayar_degisti
    yanit = client.post(gonder, _ONAY)
    assert yanit.status_code == 400 and "İmzalı EK-1 nüshasını" in yanit.content.decode()
    for tur, ad, veri in (
        (Belge.Tur.EK1_IMZALI, "a.txt", PDF),
        (Belge.Tur.EK1_IMZALI, "a.pdf", b"bozuk"),
        (Belge.Tur.EK1_IMZALI, "a.pdf", PDF + bytes(10 * 1024 * 1024)),
        (Belge.Tur.EK1_URETILEN, "a.pdf", PDF),
        (Belge.Tur.EK1_PDF, "a.pdf", PDF),
        (Belge.Tur.EK1_EXCEL, "a.xlsx", b"PK"),
    ):
        assert _yukle(client, basvuru, tur, ad, veri).status_code == 400
    imzali = _imzali_yukle(client, basvuru)
    assert client.post(gonder).status_code == 400
    assert not MaddeSonucu.objects.exists()
    with django_capture_on_commit_callbacks(execute=True):
        assert client.post(gonder, _ONAY).status_code == 302
    call_command("denetim_iscisi", "--bir-kez")
    assert not DenetimIsi.objects.filter(tur=DenetimIsi.Tur.MODEL).exists()
    basvuru.refresh_from_db()
    assert basvuru.durum == Basvuru.Durum.INCELEMEDE and basvuru.aydinlatma_okuma_zamani
    sistem, ogrenci = basvuru.history.all()[:2]
    assert sistem.history_user is None and "Ön kontrol sistemi" in sistem.history_change_reason
    assert ogrenci.durum == Basvuru.Durum.ON_KONTROLDE and ogrenci.history_user == basvuru.ogrenci
    sonuc = imzali.denetimsonucu_set.get()
    assert sonuc.denetim_isi is None
    maddeler = {m.madde: m for m in sonuc.maddeler.all()}
    assert list(maddeler) == [*range(23), 25, 26]
    for no, madde in maddeler.items():
        if no in (19, 20, 21, 22):
            assert madde.karar == Karar.BELIRSIZ
            assert madde.gerekce == "Komisyon üyesi imzalı nüshada kontrol edecek"
        else:
            assert madde.karar == Karar.DOGRU
        assert _KIMLIK not in str(madde.kanit) + madde.gerekce
    sayfa = client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).content.decode()
    assert sayfa.count("Komisyon inceleyecek") == 4 and "Yeniden tara" not in sayfa
    assert client.post(reverse("ek1_formu", args=[basvuru.pk]), _GIRDI).status_code == 403
    assert _yukle(client, basvuru, Belge.Tur.EK1_IMZALI, "a.pdf", PDF).status_code == 403


def test_imzali_belge_icin_yanlislikla_acilan_model_isi_calistirilmaz(
    client: Client, basvuru: Basvuru, settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    _olustur(client, basvuru)
    imzali = _imzali_yukle(client, basvuru)
    is_ = DenetimIsi.objects.create(basvuru=basvuru, belge=imzali)
    monkeypatch.setattr(imzali.dosya.storage, "open", lambda *_: pytest.fail("Tarama açıldı"))
    assert denetim.bekleyen_isi_al() is None
    settings.ON_KONTROL_MODEL = True
    call_command("denetim_iscisi", "--bir-kez")
    is_.refresh_from_db()
    assert is_.durum == DenetimIsi.Durum.IPTAL
    assert not MaddeSonucu.objects.exists()


def test_duzeltmede_degisen_form_yeni_uretim_ve_imza_gerektirir(
    client: Client, basvuru: Basvuru, komisyon: Kullanici
) -> None:
    adres = reverse("ek1_formu", args=[basvuru.pk])
    gonder = reverse("basvuru_gonder", args=[basvuru.pk])
    eski = _olustur(client, basvuru)
    imzali = _imzali_yukle(client, basvuru)
    assert client.post(gonder, _ONAY).status_code == 302
    basvuru.refresh_from_db()
    basvuru.duzeltme_iste(komisyon)
    basvuru.save()
    assert client.post(adres, _GIRDI).status_code == 200
    assert basvuru.belgeler.filter(etkin=True).count() == 2
    assert client.post(adres, _GIRDI | {"firma_adi": "Yeni Örnek"}).status_code == 302
    assert not basvuru.belgeler.filter(etkin=True).exists()
    assert basvuru.belgeler.filter(pk__in=[eski.pk, imzali.pk]).count() == 2
    assert client.post(gonder, _ONAY).status_code == 400
    call_command("denetim_iscisi", "--bir-kez")
    yeni = basvuru.belgeler.get(etkin=True)
    assert yeni.tur == Belge.Tur.EK1_URETILEN and yeni != eski
    assert client.post(gonder, _ONAY).status_code == 400
    assert _imzali_yukle(client, basvuru) != imzali
    assert client.post(gonder, _ONAY).status_code == 302
    basvuru.refresh_from_db()
    assert basvuru.durum == Basvuru.Durum.INCELEMEDE
    assert MaddeSonucu.objects.count() == 50


def test_uretim_sirasinda_form_degismisse_eski_cikti_yayimlanmaz(
    client: Client, basvuru: Basvuru
) -> None:
    adres = reverse("ek1_formu", args=[basvuru.pk])
    client.post(adres, _GIRDI | {"islem": "olustur"})
    is_ = denetim.bekleyen_isi_al()
    assert is_ is not None
    client.post(adres, _GIRDI | {"bitis": ""})
    denetim.isi_yurut(is_)
    is_.refresh_from_db()
    assert is_.durum == DenetimIsi.Durum.IPTAL
    assert not basvuru.belgeler.exists()


def test_formu_yalniz_sahibi_gorebilir_ve_degistirebilir(
    client: Client, basvuru: Basvuru, komisyon: Kullanici
) -> None:
    adres = reverse("ek1_formu", args=[basvuru.pk])
    client.post(adres, _GIRDI)
    diger = Kullanici.objects.create_user("diger@ornek.test")
    for kullanici, durum in [(komisyon, 403), (diger, 404)]:
        client.force_login(kullanici)
        assert client.get(adres).status_code == durum
        assert client.post(adres, _GIRDI | {"firma_adi": "Başka Firma"}).status_code == durum
    assert Ek1Formu.objects.get().firma_adi == _GIRDI["firma_adi"]


def test_hatali_tarihli_taslakta_staj_turu_degistirilebilir(
    client: Client, basvuru: Basvuru
) -> None:
    adres = reverse("ek1_formu", args=[basvuru.pk])
    client.post(adres, _GIRDI | {"bitis": "2026-07-31"})
    yanit = client.post(
        reverse("basvuru_duzenle", args=[basvuru.pk]),
        {"staj_turu": Basvuru.StajTuru.ZORUNLU_2},
    )
    assert yanit.status_code == 302
    basvuru.refresh_from_db()
    assert basvuru.staj_turu == Basvuru.StajTuru.ZORUNLU_2
    assert client.get(adres).context["form"]["bitis"].errors


@pytest.mark.parametrize("arac", ["soffice", "osascript", None])
def test_pdf_donusturucu_secimi_ve_gecici_dosyalar(
    arac: str | None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    docx = b"PK ornek belge"
    komutlar = []

    def calistir(komut: list[str], **kwargs: object) -> None:
        komutlar.append(komut)
        assert kwargs["check"] and kwargs["timeout"]
        if komut[0] == "soffice":
            assert "--headless" in komut
            assert komut[komut.index("--convert-to") + 1] == "pdf"
            kaynak = Path(komut[-1])
            hedef = Path(komut[komut.index("--outdir") + 1]) / kaynak.with_suffix(".pdf").name
        else:
            assert komut[0] == "osascript" and "Microsoft Word" in komut[2]
            kaynak, hedef = Path(komut[-3]), Path(komut[-2])
            assert kaynak.name == komut[-1]
        assert kaynak.read_bytes() == docx
        hedef.write_bytes(PDF)

    monkeypatch.setattr(belgeler.sys, "platform", "darwin")
    monkeypatch.setattr(belgeler.shutil, "which", lambda ad: ad if ad == arac else None)
    monkeypatch.setattr(belgeler.subprocess, "run", calistir)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    word = tmp_path / "Library/Containers/com.microsoft.Word/Data"
    word.mkdir(parents=True)
    dizin_mi = Path.is_dir
    monkeypatch.setattr(
        Path, "is_dir", lambda yol: yol == Path("/Applications/Microsoft Word.app") or dizin_mi(yol)
    )
    assert belgeler.pdf_donustur(docx) == (PDF if arac else None)
    assert [komut[0] for komut in komutlar] == ([arac] if arac else [])
    if arac:
        assert not Path(komutlar[0][-1 if arac == "soffice" else -3]).parent.exists()


def test_2027_bitisi_yayimlanmamis_takvim_basvuruyu_engellemez(
    client: Client, basvuru: Basvuru
) -> None:
    """W-41 Y1 (K-39): 2027 yaz penceresinin bitişi henüz yok; EK-1 yine de üretilir."""
    from staj_denetim.takvim import is_gunleri

    bas = date(2027, 7, 5)
    son = is_gunleri(bas, date(2027, 9, 30), False)[19]
    girdi = _GIRDI | {"baslangic": bas.isoformat(), "bitis": son.isoformat()}
    yanit = client.post(reverse("ek1_formu", args=[basvuru.pk]), girdi | {"islem": "olustur"})

    assert yanit.status_code == 302
    assert DenetimIsi.objects.exists()
    sayfa = client.get(reverse("ek1_formu", args=[basvuru.pk]))
    madde = next(m for m in sayfa.context["maddeler"] if m.madde == 26)
    assert madde.karar == Karar.BELIRSIZ and madde.kanit["takvim_eksik"]


def test_yurt_disi_stajinda_yabanci_telefonla_ek1_uretilir(
    client: Client, basvuru: Basvuru
) -> None:
    """W-41 Y2: yurt dışındaki firma ve yetkili ülke koduyla yazılır, form engellemez."""
    girdi = _GIRDI | {
        "yurt_disi": "E",
        "firma_telefonu": "+49 30 1234567",
        "yetkili_telefon": "+49 30 7654321",
    }
    yanit = client.post(reverse("ek1_formu", args=[basvuru.pk]), girdi | {"islem": "olustur"})
    assert yanit.status_code == 302 and DenetimIsi.objects.exists()
