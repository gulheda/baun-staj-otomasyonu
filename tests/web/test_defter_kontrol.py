from datetime import date
from io import BytesIO
from pathlib import Path
from time import monotonic

import pytest
from basvurular.defter_kontrol import TARANMIS, Bulgu, defter_on_kontrol
from basvurular.models import Basvuru, Belge, Ek1Formu, Kullanici
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse
from pypdfium2 import PdfiumError
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

pytestmark = pytest.mark.django_db

# 24.08–29.08.2026: pazartesi–cumartesi; 30.08 pazar ve resmî tatil. İş günü 5.
GUNLER = ["24.08.2026", "25.08.2026", "26.08.2026", "27.08.2026", "28.08.2026"]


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


def _pdf(sayfalar: list[list[str]]) -> bytes:
    cikti = BytesIO()
    tuval = Canvas(cikti)
    for satirlar in sayfalar:
        for sira, satir in enumerate(satirlar):
            tuval.drawString(40, 780 - 20 * sira, satir)
        tuval.showPage()
    tuval.save()
    return cikti.getvalue()


def _defter(*gunler: str, kapak: list[str] | None = None, ek: list[str] | None = None) -> list:
    sayfalar = [[g, f"Yapilan is {no}"] for no, g in enumerate(gunler or GUNLER, start=1)]
    sayfalar[-1] += ek or []
    return [kapak or ["STAJ DEFTERI", "DENİZ ÖRNEK".replace("İ", "I"), "202313709901"], *sayfalar]


def _bulgular(basvuru: Basvuru, sayfalar: list) -> list[tuple]:
    return [(b.sayfa, b.metin) for b in defter_on_kontrol(_pdf(sayfalar), basvuru)]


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


def test_vlog_baglantisi_aranmaz(basvuru: Basvuru) -> None:
    """K-39: defterde vlog/QR şartı yok; bağlantısız defter temizdir."""
    assert _bulgular(basvuru, _defter()) == []


def test_taranmis_ve_kismen_taranmis(basvuru: Basvuru) -> None:
    assert defter_on_kontrol(_pdf([[]] * 6), basvuru) == [Bulgu(None, TARANMIS)]
    sayfalar = _defter()
    sayfalar[2] = []
    assert _bulgular(basvuru, sayfalar) == [
        (None, "Metni okunamayan sayfalar: 3. Gözle bakın."),
        (None, "Sayfası olmayan iş günleri (okunamayan sayfalarda olabilir): 25.08.2026."),
    ]
    # Yalnız kapakta metin varsa gün denetimi yapılamaz.
    assert [m for _, m in _bulgular(basvuru, [sayfalar[0], [], [], [], [], ["Imza"]])] == [
        "Metni okunamayan sayfalar: 2, 3, 4, 5. Gözle bakın.",
        "Sayfası olmayan iş günleri (okunamayan sayfalarda olabilir): " + ", ".join(GUNLER) + ".",
    ]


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


def test_kotu_niyetli_kucuk_pdf_hizli_biter(basvuru: Basvuru) -> None:
    cikti = BytesIO()
    tuval = Canvas(cikti, pageCompression=1)
    for _ in range(10):
        tuval.drawString(0, 700, "[" * 30_000)
        tuval.showPage()
    tuval.save()
    assert len(cikti.getvalue()) < 10_000
    basla = monotonic()
    defter_on_kontrol(cikti.getvalue(), basvuru)
    assert monotonic() - basla < 1


@pytest.mark.parametrize("imza_tarihi", ["31.08.2026", "28.08.2026"])
def test_her_sayfadaki_imza_tarihi_gun_sayilmaz(basvuru: Basvuru, imza_tarihi: str) -> None:
    sayfalar = _defter()
    for sayfa in sayfalar[1:]:
        sayfa.append(f"Onay: {imza_tarihi}")
    assert _bulgular(basvuru, sayfalar) == []


def test_yalniz_ilk_tarih_gunun_tarihidir(basvuru: Basvuru) -> None:
    sayfalar = _defter()
    sayfalar[1].append("Yonetmelik tarihi 01.01.2020")
    assert _bulgular(basvuru, sayfalar) == []


@pytest.mark.parametrize("ust", [
    ["Staj: 24.08.2026 - 28.08.2026"],
    ["Staj baslangic: 24.08.2026 Bitis: 28.08.2026"],
    ["Baslangic 24.08.2026", "Son 28.08.2026"],  # ayrı satırlar: çoğu sayfada yinelenir
])
def test_aralik_ust_bilgisi_gun_sayilmaz(basvuru: Basvuru, ust: list[str]) -> None:
    sayfalar = _defter()
    for sayfa in sayfalar[1:]:
        sayfa[:0] = ust
    assert _bulgular(basvuru, sayfalar) == []
    for sayfa, gun in zip(sayfalar[1:], GUNLER, strict=True):
        sayfa.remove(gun)  # günlük tarih yazılmamışsa üst bilgi günü doldurmaz
    assert any(m.startswith("Sayfası olmayan iş günleri") for _, m in _bulgular(basvuru, sayfalar))


@pytest.mark.parametrize("bicim", [
    "24.08.26", "24-08-2026", "24 . 08 . 2026", "24 08 2026", "24 Ağustos 2026",
    "24 AĞUSTOS 2026", "Tarih: 24/08/26",
])
def test_tarih_bicimleri(basvuru: Basvuru, bicim: str) -> None:
    pdfmetrics.registerFont(TTFont("Vera", "Vera.ttf"))  # reportlab ile gelir; "Ğ" içerir
    cikti = BytesIO()
    tuval = Canvas(cikti)
    for satirlar in _defter(bicim, *GUNLER[1:]):
        tuval.setFont("Vera", 12)
        for sira, satir in enumerate(satirlar):
            tuval.drawString(40, 780 - 20 * sira, satir)
        tuval.showPage()
    tuval.save()
    assert defter_on_kontrol(cikti.getvalue(), basvuru) == []


def test_bolum_numarasi_tarih_sayilmaz(basvuru: Basvuru) -> None:
    sayfalar = _defter()
    sayfalar[1].insert(0, "Bolum 4.2.15")
    assert _bulgular(basvuru, sayfalar) == []


def test_imza_cizgisi_alt_satirda_sablon_sayilmaz(basvuru: Basvuru) -> None:
    assert _bulgular(basvuru, _defter(ek=["Imza / Kase", "......................"])) == []


def test_goruntu_kapakta_ad_aranmaz(basvuru: Basvuru) -> None:
    sayfalar = _defter()
    sayfalar[0] = []
    assert _bulgular(basvuru, sayfalar) == [(1, "Kapak metni okunamadı, gözle bakın.")]


def _ek1(basvuru: Basvuru, **alanlar: object) -> None:
    Ek1Formu.objects.create(basvuru=basvuru, calisan_sayisi=5, muhendis_sayisi=2, **alanlar)


def test_donem_stajinda_secili_gunler(basvuru: Basvuru) -> None:
    basvuru.staj_turu = Basvuru.StajTuru.DONEM
    basvuru.save()
    _ek1(basvuru, staj_gunleri=[0, 2], cumartesi="H")
    assert _bulgular(basvuru, _defter("24.08.2026", "26.08.2026", "27.08.2026")) == [
        (4, "27.08.2026: staj günü değil.")
    ]


def test_cumartesi_beyani(basvuru: Basvuru) -> None:
    _ek1(basvuru, cumartesi="E")
    assert _bulgular(basvuru, _defter(*GUNLER, "29.08.2026")) == []


def test_yarim_gun_tam_is_gunu_beklenir(basvuru: Basvuru) -> None:
    # K-38: 28 Ekim (yarım gün) tam iş günü sayılır, 29 Ekim bayram sayılmaz.
    basvuru.baslangic_tarihi, basvuru.bitis_tarihi = date(2026, 10, 26), date(2026, 10, 30)
    tam = ["26.10.2026", "27.10.2026", "28.10.2026", "30.10.2026"]
    assert _bulgular(basvuru, _defter(*tam)) == []
    eksik = _bulgular(basvuru, _defter(*tam[:2], tam[3]))
    assert any("Eksik sayfa" in metin for _, metin in eksik)


def test_metin_cikarilamazsa_panel_soyler(
    client: Client, basvuru: Basvuru, komisyon: Kullanici, monkeypatch: pytest.MonkeyPatch
) -> None:
    client.force_login(basvuru.ogrenci)
    client.post(reverse("belge_yukle", args=[basvuru.pk]), {
        "tur": Belge.Tur.DEFTER, "dosya": SimpleUploadedFile("defter.pdf", _pdf(_defter())),
    })

    def patla(_: bytes) -> None:
        raise PdfiumError("metin")

    monkeypatch.setattr("basvurular.defter_kontrol.pdf_metinleri", patla)
    cache.clear()  # yüklemede hesaplanan sonuç (Ö7) atılır
    client.force_login(komisyon)
    sayfa = client.get(reverse("defter_incele", args=[basvuru.pk])).text
    assert "Otomatik kontrol yapılamadı" in sayfa


def test_baska_ogrenci_bulgulari_goremez(client: Client, basvuru: Basvuru) -> None:
    baskasi = Kullanici.objects.create_user("baska@example.test", ogrenci_no="202313709902")
    client.force_login(baskasi)
    assert client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).status_code == 404


@pytest.mark.parametrize("parca", ["[", "1.1.", "24.08.2026 ", ".", "1 "])
def test_200_sayfalik_uzun_satirlar_sinirli_surer(
    basvuru: Basvuru, monkeypatch: pytest.MonkeyPatch, parca: str
) -> None:
    sayfa = (parca * 20_000)[:20_000]  # sayfa başına okunan azami metin
    monkeypatch.setattr(
        "basvurular.defter_kontrol.pdf_metinleri", lambda _: [sayfa] * 200
    )
    basla = monotonic()
    defter_on_kontrol(b"", basvuru)
    assert monotonic() - basla < 5


def test_on_kontrol_yuklemede_bir_kez_hesaplanir(
    client: Client, basvuru: Basvuru, komisyon: Kullanici, monkeypatch: pytest.MonkeyPatch
) -> None:
    """W-41 Ö7: sayfa açılışları ön kontrolü yeniden çalıştırmaz."""
    from basvurular import defter

    cagri = []
    gercek = defter.defter_on_kontrol
    monkeypatch.setattr(defter, "defter_on_kontrol", lambda *a: cagri.append(1) or gercek(*a))
    client.force_login(basvuru.ogrenci)
    client.post(reverse("belge_yukle", args=[basvuru.pk]), {
        "tur": Belge.Tur.DEFTER, "dosya": SimpleUploadedFile("defter.pdf", _pdf(_defter())),
    })
    assert len(cagri) == 1
    for _ in range(2):
        assert "Otomatik kontrolde sorun yok" in client.get(reverse("basvurularim")).text
        client.get(reverse("basvuru_ayrinti", args=[basvuru.pk]))
    client.force_login(komisyon)
    client.get(reverse("defter_incele", args=[basvuru.pk]))
    assert len(cagri) == 1


def test_kucuk_resimler_tek_erisim_kaydi_yazar(
    client: Client, basvuru: Basvuru, komisyon: Kullanici
) -> None:
    """W-41 K11: defterin bütün sayfaları açılınca erişim kaydı sayfa başına yazılmaz."""
    from basvurular.models import BelgeErisimKaydi

    client.force_login(basvuru.ogrenci)
    client.post(reverse("belge_yukle", args=[basvuru.pk]), {
        "tur": Belge.Tur.DEFTER, "dosya": SimpleUploadedFile("defter.pdf", _pdf(_defter())),
    })
    belge = basvuru.belgeler.get(tur=Belge.Tur.DEFTER)
    client.force_login(komisyon)
    for no in range(1, 7):
        assert client.get(reverse("defter_sayfa", args=[belge.pk, no])).status_code == 200
    assert BelgeErisimKaydi.objects.filter(belge=belge, kullanici=komisyon).count() == 1
