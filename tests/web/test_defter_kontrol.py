from datetime import date
from io import BytesIO
from pathlib import Path

import pytest
from basvurular.defter_kontrol import TARANMIS, Bulgu, defter_on_kontrol
from basvurular.models import Basvuru, Belge, Kullanici
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse
from reportlab.pdfgen.canvas import Canvas

pytestmark = pytest.mark.django_db

# 24.08–29.08.2026: pazartesi–cumartesi; 30.08 pazar ve resmî tatil. İş günü 5.
GUNLER = ["24.08.2026", "25.08.2026", "26.08.2026", "27.08.2026", "28.08.2026"]
VLOG = "https://example.test/vlog"


@pytest.fixture(autouse=True)
def medya_dizini(settings, tmp_path: Path) -> None:
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture
def basvuru(ogrenci: Kullanici) -> Basvuru:
    ogrenci.first_name, ogrenci.last_name, ogrenci.ogrenci_no = "Deniz", "Örnek", "202313709901"
    ogrenci.save()
    return Basvuru.objects.create(
        ogrenci=ogrenci, durum=Basvuru.Durum.STAJDA, staj_turu=Basvuru.StajTuru.ZORUNLU_1,
        baslangic_tarihi=date(2026, 8, 24), bitis_tarihi=date(2026, 8, 29),
    )


def _pdf(sayfalar: list[list[str]], baglanti: str = "") -> bytes:
    cikti = BytesIO()
    tuval = Canvas(cikti)
    for no, satirlar in enumerate(sayfalar, start=1):
        for sira, satir in enumerate(satirlar):
            tuval.drawString(40, 780 - 20 * sira, satir)
        if baglanti and no == len(sayfalar):
            tuval.linkURL(baglanti, (40, 40, 200, 60))
        tuval.showPage()
    tuval.save()
    return cikti.getvalue()


def _defter(*gunler: str, kapak: list[str] | None = None, ek: list[str] | None = None) -> list:
    sayfalar = [[g, f"Yapilan is {no}"] for no, g in enumerate(gunler or GUNLER, start=1)]
    sayfalar[-1] += [VLOG, *(ek or [])]
    return [kapak or ["STAJ DEFTERI", "DENİZ ÖRNEK".replace("İ", "I"), "202313709901"], *sayfalar]


def _bulgular(basvuru: Basvuru, sayfalar: list, baglanti: str = "") -> list[tuple]:
    return [(b.sayfa, b.metin) for b in defter_on_kontrol(_pdf(sayfalar, baglanti), basvuru)]


def test_temiz_defterde_bulgu_yok(basvuru: Basvuru) -> None:
    assert _bulgular(basvuru, _defter()) == []
    # gg/aa/yyyy da okunur; İmza ve kaşe çizgisi şablon sayılmaz.
    temiz = _defter(*[g.replace(".", "/") for g in GUNLER], ek=["Imza: ....................."])
    assert _bulgular(basvuru, temiz) == []


def test_eksik_sayfa_ve_eksik_gun(basvuru: Basvuru) -> None:
    assert _bulgular(basvuru, _defter(*GUNLER[:3])) == [
        (None, "Eksik sayfa: 4 sayfa var, en az 6 olmalı (kapak + 5 iş günü)."),
        (None, "Sayfası olmayan iş günleri: 27.08.2026, 28.08.2026."),
    ]


@pytest.mark.parametrize(("tarih", "neden"), [
    ("30.08.2026", "30.08.2026: staj aralığı dışında."),
    ("17.08.2026", "17.08.2026: staj aralığı dışında."),
    ("29.08.2026", "29.08.2026: cumartesi."),
    ("31.02.2026", "31.02.2026: geçersiz tarih."),
])
def test_gecersiz_tarih(basvuru: Basvuru, tarih: str, neden: str) -> None:
    assert _bulgular(basvuru, _defter(*GUNLER, tarih))[0] == (7, neden)


def test_resmi_tatil(basvuru: Basvuru) -> None:
    basvuru.baslangic_tarihi = date(2026, 8, 30)
    basvuru.bitis_tarihi = date(2026, 8, 31)
    metinler = [m for _, m in _bulgular(basvuru, _defter("30.08.2026", "31.08.2026"))]
    assert metinler == ["30.08.2026: Zafer Bayramı."]


def test_tekrarlanan_tarih_ve_ayni_icerik(basvuru: Basvuru) -> None:
    sayfalar = _defter(*GUNLER, GUNLER[0])
    assert _bulgular(basvuru, sayfalar) == [
        (2, "24.08.2026 tarihi birden fazla sayfada: 2, 7.")
    ]
    sayfalar = _defter()
    sayfalar[2][1] = sayfalar[1][1]  # tarih farklı, içerik kopya
    assert _bulgular(basvuru, sayfalar) == [(2, "Aynı içerikli sayfalar: 2, 3.")]


@pytest.mark.parametrize("satir", ["[Tarihi Giriniz]", "Konu: ......................"])
def test_sablon_metni(basvuru: Basvuru, satir: str) -> None:
    assert _bulgular(basvuru, _defter(ek=[satir])) == [(6, "Doldurulmamış şablon alanı.")]


def test_kapak_eslesmesi(basvuru: Basvuru) -> None:
    sayfalar = _defter(kapak=["Baska Ogrenci", "2023137099010"])
    assert _bulgular(basvuru, sayfalar) == [
        (1, "Kapakta öğrenci adı bulunamadı."),
        (1, "Kapakta öğrenci numarası bulunamadı."),
    ]


def test_vlog_baglantisi_metin_ya_da_aciklama(basvuru: Basvuru) -> None:
    sayfalar = _defter()
    sayfalar[-1].remove(VLOG)
    assert _bulgular(basvuru, sayfalar) == [(6, "Vlog bağlantısı bulunamadı.")]
    assert _bulgular(basvuru, sayfalar, baglanti=VLOG) == []
    assert _bulgular(basvuru, sayfalar, baglanti="mailto:a@example.test") != []


def test_taranmis_ve_kismen_taranmis(basvuru: Basvuru) -> None:
    assert defter_on_kontrol(_pdf([[]] * 6), basvuru) == [Bulgu(None, TARANMIS)]
    sayfalar = _defter()
    sayfalar[2] = []
    assert _bulgular(basvuru, sayfalar) == [(None, "Metni okunamayan sayfalar: 3. Gözle bakın.")]


@pytest.mark.parametrize(("gunler", "satir"), [
    (GUNLER, "Otomatik kontrolde sorun yok"),
    (GUNLER[:4], "Sayfası olmayan iş günleri: 28.08.2026."),
])
def test_bulgular_hocaya_ve_ogrenciye_gorunur(
    client: Client, basvuru: Basvuru, komisyon: Kullanici, gunler: list[str], satir: str
) -> None:
    client.force_login(basvuru.ogrenci)
    yanit = client.post(reverse("belge_yukle", args=[basvuru.pk]), {
        "tur": Belge.Tur.DEFTER,
        "dosya": SimpleUploadedFile("defter.pdf", _pdf(_defter(*gunler))),
    })
    assert yanit.status_code == 302  # bulgu yüklemeyi geri çevirmez
    assert satir in client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).text
    client.force_login(komisyon)
    sayfa = client.get(reverse("defter_incele", args=[basvuru.pk])).text
    assert satir in sayfa and "Gözle bakın: imza ve kaşe" in sayfa
