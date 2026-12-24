from datetime import date
from hashlib import sha256
from pathlib import Path
from uuid import UUID

import pytest
from basvurular.models import Basvuru, Belge, BelgeErisimKaydi, Kullanici, OtomatikIslem
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.test import Client
from django.urls import reverse
from django.utils import timezone

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.4\nOrnek belge"
EXCEL = b"PK\x03\x04Ornek dosya"
BILGILER = {
    "staj_turu": Basvuru.StajTuru.ZORUNLU_1,
    "firma_adi": "Örnek Firma",
    "baslangic_tarihi": "2026-08-03",
    "bitis_tarihi": "2026-08-28",
}


@pytest.fixture(autouse=True)
def gecici_medya(settings, tmp_path: Path) -> None:
    settings.ON_KONTROL_MODEL = True
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture
def basvuru(client: Client, ogrenci: Kullanici) -> Basvuru:
    client.force_login(ogrenci)
    yanit = client.post(reverse("basvuru_yeni"), BILGILER)
    basvuru = Basvuru.objects.get(ogrenci=ogrenci)
    assert yanit.status_code == 302
    assert yanit.url == reverse("basvuru_ayrinti", args=[basvuru.pk])
    return basvuru


def _yukle(
    client: Client, basvuru: Basvuru, tur: Belge.Tur, ad: str, icerik: bytes
) -> HttpResponse:
    return client.post(
        reverse("belge_yukle", args=[basvuru.pk]),
        {"tur": tur, "dosya": SimpleUploadedFile(ad, icerik)},
    )


@pytest.fixture
def zorunlu_belgeler(client: Client, basvuru: Basvuru) -> tuple[Belge, Belge]:
    assert _yukle(client, basvuru, Belge.Tur.EK1_PDF, "ornek.pdf", PDF).status_code == 302
    assert _yukle(client, basvuru, Belge.Tur.EK1_EXCEL, "ornek.xlsx", EXCEL).status_code == 302
    return (
        basvuru.belgeler.get(tur=Belge.Tur.EK1_PDF),
        basvuru.belgeler.get(tur=Belge.Tur.EK1_EXCEL),
    )


def test_ogrenci_basvuru_olusturur_ve_gonderir(
    client: Client, ogrenci: Kullanici, basvuru: Basvuru, zorunlu_belgeler: tuple[Belge, Belge]
) -> None:
    assert basvuru.durum == Basvuru.Durum.TASLAK
    assert basvuru.firma_adi == "Örnek Firma"
    assert basvuru.baslangic_tarihi == date(2026, 8, 3)
    assert basvuru.bitis_tarihi == date(2026, 8, 28)
    liste = client.get(reverse("basvurularim")).content.decode()
    assert "Yeni başvuru" in liste
    assert "Taslak" in liste
    assert timezone.localdate(basvuru.olusturma).strftime("%d.%m.%Y") in liste
    ayrinti = client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).content.decode()
    assert "Aydınlatma metnini okudum" in ayrinti
    assert reverse("aydinlatma_metni") in ayrinti
    assert "kanuni yükümlülük" in client.get(reverse("aydinlatma_metni")).content.decode()

    baslama = timezone.now()
    yanit = client.post(
        reverse("basvuru_gonder", args=[basvuru.pk]), {"aydinlatma_okundu": "on"}
    )
    assert yanit.status_code == 302
    basvuru.refresh_from_db()
    assert basvuru.durum == Basvuru.Durum.ON_KONTROLDE
    assert baslama <= basvuru.aydinlatma_okuma_zamani <= timezone.now()
    yeni, eski = basvuru.history.all()
    assert (eski.durum, yeni.durum, yeni.history_user) == (
        Basvuru.Durum.TASLAK, Basvuru.Durum.ON_KONTROLDE, ogrenci
    )
    assert yeni.aydinlatma_okuma_zamani == basvuru.aydinlatma_okuma_zamani
    assert len(zorunlu_belgeler) == basvuru.belgeler.count() == 2


def test_tarih_sirasi_dogrulanir_ve_taslak_duzenlenebilir(
    client: Client, basvuru: Basvuru
) -> None:
    yeni = reverse("basvuru_yeni")
    duzenle = reverse("basvuru_duzenle", args=[basvuru.pk])
    for adres in (yeni, duzenle):
        yanit = client.post(adres, {**BILGILER, "bitis_tarihi": "2026-08-02"})
        assert "Bitiş tarihi başlangıçtan önce olamaz." in yanit.content.decode()
    assert Basvuru.objects.count() == 1
    basvuru.refresh_from_db()
    assert basvuru.bitis_tarihi == date(2026, 8, 28)
    assert client.get(duzenle).context["form"].initial["firma_adi"] == "Örnek Firma"
    assert client.post(duzenle, {**BILGILER, "firma_adi": "Örnek Firma 2"}).status_code == 302
    basvuru.refresh_from_db()
    assert basvuru.firma_adi == "Örnek Firma 2"


@pytest.mark.parametrize(
    ("tur", "ad", "icerik", "hata"),
    [
        (Belge.Tur.EK1_PDF, "sahte.pdf", EXCEL, "içeriği .pdf biçimiyle uyuşmuyor"),
        (Belge.Tur.EK2_PDF, "sahte.pdf", b"metin", "içeriği .pdf biçimiyle uyuşmuyor"),
        (Belge.Tur.EK1_PDF, "buyuk.pdf", PDF + b" " * (10 * 1024**2), "en fazla 10 MB"),
        (Belge.Tur.EK2_PDF, "ornek.docx", PDF, ".pdf uzantılı dosya yükleyin"),
        (Belge.Tur.EK1_EXCEL, "ornek.xls", EXCEL, ".xlsx uzantılı dosya yükleyin"),
        (Belge.Tur.EK1_EXCEL, "sahte.xlsx", PDF, "içeriği .xlsx biçimiyle uyuşmuyor"),
        (Belge.Tur.EK1_EXCEL, "buyuk.xlsx", EXCEL + b" " * (5 * 1024**2), "en fazla 5 MB"),
    ],
)
def test_gecersiz_belge_reddedilir(
    client: Client, basvuru: Basvuru, tmp_path: Path,
    tur: Belge.Tur, ad: str, icerik: bytes, hata: str,
) -> None:
    yanit = _yukle(client, basvuru, tur, ad, icerik)
    assert yanit.status_code == 400
    assert hata in yanit.content.decode()
    assert not basvuru.belgeler.exists()
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    ("etkin_turler", "okundu", "hatalar"),
    [
        ((), True, ("EK-1 PDF belgesini", "EK-1 Excel belgesini")),
        ((Belge.Tur.EK1_PDF,), True, ("EK-1 Excel belgesini",)),
        ((Belge.Tur.EK1_EXCEL,), True, ("EK-1 PDF belgesini",)),
        (
            (Belge.Tur.EK1_PDF, Belge.Tur.EK1_EXCEL),
            False,
            ("Aydınlatma metnini okuduğunuzu işaretleyin",),
        ),
    ],
)
def test_eksik_gonderim_durumu_degistirmez(
    client: Client, basvuru: Basvuru, etkin_turler: tuple[Belge.Tur, ...],
    okundu: bool, hatalar: tuple[str, ...],
) -> None:
    for tur in etkin_turler:
        ad, icerik = ("ornek.pdf", PDF) if tur == Belge.Tur.EK1_PDF else ("ornek.xlsx", EXCEL)
        assert _yukle(client, basvuru, tur, ad, icerik).status_code == 302
    yanit = client.post(
        reverse("basvuru_gonder", args=[basvuru.pk]),
        {"aydinlatma_okundu": "on"} if okundu else {},
    )
    assert yanit.status_code == 400
    for hata in hatalar:
        assert hata in yanit.content.decode()
    basvuru.refresh_from_db()
    assert basvuru.durum == Basvuru.Durum.TASLAK
    assert basvuru.aydinlatma_okuma_zamani is None
    assert basvuru.history.count() == 1


def test_belge_indirme_yetkisi_ve_erisim_kaydi(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, basvuru: Basvuru,
    zorunlu_belgeler: tuple[Belge, Belge],
) -> None:
    belge, _ = zorunlu_belgeler
    adres = reverse("belge_indir", args=[belge.pk])
    diger = Kullanici.objects.create_user("diger@ornek.test")
    yonetici = Kullanici.objects.create_user("yonetici@ornek.test", rol=Kullanici.Rol.YONETICI)
    client.force_login(diger)
    assert client.get(adres).status_code == 404
    assert client.get(adres, {"goruntule": "1"}).status_code == 404
    assert client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).status_code == 404
    assert client.post(reverse("basvuru_duzenle", args=[basvuru.pk]), BILGILER).status_code == 404
    assert _yukle(client, basvuru, Belge.Tur.EK1_PDF, "ornek.pdf", PDF).status_code == 404
    assert client.post(reverse("basvuru_gonder", args=[basvuru.pk])).status_code == 404
    client.logout()
    assert client.get(adres).status_code == 404
    assert not BelgeErisimKaydi.objects.exists()

    for kullanici in (ogrenci, komisyon, yonetici):
        client.force_login(kullanici)
        assert adres in client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).content.decode()
        once = timezone.now()
        yanit = client.get(adres)
        assert yanit.status_code == 200
        assert b"".join(yanit.streaming_content) == PDF
        assert yanit.headers["Content-Type"] == "application/pdf"
        assert yanit.headers["Content-Disposition"] == 'attachment; filename="ornek.pdf"'
        assert "no-store" in yanit.headers["Cache-Control"]
        kayit = BelgeErisimKaydi.objects.get(belge=belge, kullanici=kullanici)
        assert once <= kayit.erisim_zamani <= timezone.now()
    assert BelgeErisimKaydi.objects.count() == 3

    yanit = client.get(adres, {"goruntule": "1"})
    assert yanit.status_code == 200
    assert b"".join(yanit.streaming_content) == PDF
    assert yanit.headers["Content-Disposition"] == 'inline; filename="ornek.pdf"'
    assert BelgeErisimKaydi.objects.filter(belge=belge, kullanici=yonetici).count() == 2


def test_gonderim_kilitler_duzeltmede_yeni_belge_yuklenebilir(
    client: Client, ogrenci: Kullanici, basvuru: Basvuru, zorunlu_belgeler: tuple[Belge, Belge]
) -> None:
    eski_pdf, excel = zorunlu_belgeler
    duzenle = reverse("basvuru_duzenle", args=[basvuru.pk])
    gonder = reverse("basvuru_gonder", args=[basvuru.pk])
    onay = {"aydinlatma_okundu": "on"}
    assert client.post(gonder, onay).status_code == 302
    basvuru.refresh_from_db()
    onceki_okuma = basvuru.aydinlatma_okuma_zamani
    assert client.get(duzenle).status_code == 403
    assert client.post(duzenle, {**BILGILER, "firma_adi": "Örnek Firma 2"}).status_code == 403
    assert _yukle(client, basvuru, Belge.Tur.EK1_PDF, "yeni.pdf", PDF).status_code == 403
    assert client.post(gonder, onay).status_code == 403
    assert basvuru.belgeler.count() == 2

    basvuru.on_kontrol_duzeltme(OtomatikIslem.ON_KONTROL)
    basvuru.save()
    assert client.post(duzenle, {**BILGILER, "firma_adi": "Örnek Firma 2"}).status_code == 302
    assert _yukle(client, basvuru, Belge.Tur.EK1_PDF, "yeni.pdf", PDF + b" yeni").status_code == 302
    eski_pdf.refresh_from_db()
    assert eski_pdf.etkin is False
    assert Path(eski_pdf.dosya.path).read_bytes() == PDF
    yeni_pdf = basvuru.belgeler.get(tur=Belge.Tur.EK1_PDF, etkin=True)
    assert yeni_pdf.ozgun_ad == "yeni.pdf"
    assert basvuru.belgeler.get(tur=Belge.Tur.EK1_EXCEL, etkin=True) == excel

    assert client.post(gonder).status_code == 400
    assert client.post(gonder, onay).status_code == 302
    basvuru.refresh_from_db()
    assert basvuru.durum == Basvuru.Durum.ON_KONTROLDE
    assert basvuru.firma_adi == "Örnek Firma 2"
    assert basvuru.aydinlatma_okuma_zamani > onceki_okuma
    assert basvuru.history.first().history_user == ogrenci


def test_dosya_ozgun_addan_bagimsiz_ve_medya_yolu_kapali(
    client: Client, ogrenci: Kullanici, basvuru: Basvuru, tmp_path: Path, settings,
) -> None:
    settings.DEBUG = True
    assert _yukle(client, basvuru, Belge.Tur.EK2_PDF, "ornek-staj.PDF", PDF).status_code == 302
    belge = basvuru.belgeler.get()
    yol = Path(belge.dosya.name)
    assert yol.parent == Path("basvurular") / str(basvuru.pk)
    assert yol.suffix == ".pdf"
    assert str(UUID(yol.stem, version=4)) == yol.stem
    assert (tmp_path / yol).read_bytes() == PDF
    assert belge.ozgun_ad == "ornek-staj.PDF"
    assert belge.boyut == len(PDF)
    assert belge.sha256 == sha256(PDF).hexdigest()
    assert belge.yukleyen == ogrenci
    assert belge.yukleme_zamani is not None
    assert client.get(belge.dosya.url).status_code == 404
    assert not BelgeErisimKaydi.objects.exists()


def test_ayni_turde_ikinci_etkin_belge_veritabaninda_reddedilir(
    zorunlu_belgeler: tuple[Belge, Belge],
) -> None:
    belge, _ = zorunlu_belgeler
    belge.pk = None
    with pytest.raises(IntegrityError), transaction.atomic():
        belge.save(force_insert=True)


def test_basarisiz_yukleme_onceki_belgeyi_korur(
    client: Client, basvuru: Basvuru, zorunlu_belgeler: tuple[Belge, Belge],
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    def kayit_hatasi(*args: object, **kwargs: object) -> None:
        raise IntegrityError("Test kayıt hatası")

    monkeypatch.setattr(Belge, "save", kayit_hatasi)
    with pytest.raises(IntegrityError, match="Test kayıt hatası"):
        _yukle(client, basvuru, Belge.Tur.EK1_PDF, "yeni.pdf", PDF + b" yeni")
    eski_pdf, _ = zorunlu_belgeler
    eski_pdf.refresh_from_db()
    assert eski_pdf.etkin
    assert basvuru.belgeler.count() == 2
    assert list(tmp_path.rglob("*.pdf")) == [Path(eski_pdf.dosya.path)]


def test_depolama_yarida_kalirsa_yetim_dosya_silinir(
    client: Client, basvuru: Basvuru, zorunlu_belgeler: tuple[Belge, Belge],
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    eski_pdf, _ = zorunlu_belgeler
    depo = eski_pdf.dosya.storage
    asil_yaz = depo._save

    def yarim_yaz(ad: str, dosya: ContentFile) -> str:
        asil_yaz(ad, ContentFile(dosya.read(8)))
        assert (tmp_path / ad).is_file()
        raise OSError("Test yazma hatası")

    monkeypatch.setattr(depo, "_save", yarim_yaz)
    with pytest.raises(OSError, match="Test yazma hatası"):
        _yukle(client, basvuru, Belge.Tur.EK1_PDF, "yeni.pdf", PDF + b" yeni")
    eski_pdf.refresh_from_db()
    assert eski_pdf.etkin
    assert basvuru.belgeler.count() == 2
    assert list(tmp_path.rglob("*.pdf")) == [Path(eski_pdf.dosya.path)]
    assert Path(eski_pdf.dosya.path).read_bytes() == PDF


def test_admin_belgeler_ve_erisim_kayitlari_salt_okunur(
    client: Client, zorunlu_belgeler: tuple[Belge, Belge],
) -> None:
    belge, _ = zorunlu_belgeler
    yonetici = Kullanici.objects.create_superuser("yonetici@ornek.test")
    client.force_login(yonetici)
    indir = reverse("belge_indir", args=[belge.pk])
    assert b"".join(client.get(indir).streaming_content) == PDF
    kayit = BelgeErisimKaydi.objects.get()
    for model, nesne in (("belge", belge), ("belgeerisimkaydi", kayit)):
        ad = f"admin:basvurular_{model}"
        assert client.get(reverse(f"{ad}_changelist")).status_code == 200
        assert client.get(reverse(f"{ad}_add")).status_code == 403
        duzenle = reverse(f"{ad}_change", args=[nesne.pk])
        yanit = client.get(duzenle)
        assert yanit.status_code == 200
        assert client.post(duzenle).status_code == 403
        assert client.post(reverse(f"{ad}_delete", args=[nesne.pk])).status_code == 403
        if model == "belge":
            assert indir in yanit.content.decode()
            assert belge.dosya.url not in yanit.content.decode()
