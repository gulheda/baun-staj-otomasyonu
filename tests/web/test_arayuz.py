import re
from datetime import date
from pathlib import Path

import pytest
from basvurular.models import Basvuru, Ek1Formu, Kullanici
from basvurular.templatetags.arayuz import adimlar, is_gunu
from django.test import Client
from django.urls import reverse

UYGULAMA = Path(__file__).resolve().parents[2] / "web" / "basvurular"
SABLONLAR = UYGULAMA / "templates" / "basvurular"
STATIK = UYGULAMA / "static" / "basvurular"
PARCALAR = {"base.html", "hoca_kararlari.html", "tanitim_seridi.html"}


def _tam_sayfalar() -> list[Path]:
    return [
        yol
        for yol in SABLONLAR.glob("*.html")
        if yol.name not in PARCALAR and not yol.name.startswith("_")
    ]


def _arayuz_dosyalari() -> list[Path]:
    return [*SABLONLAR.rglob("*.html"), *STATIK.rglob("*.css"), *STATIK.rglob("*.js")]


def test_dis_kaynak_yok_ve_yazi_tipi_yerelde() -> None:
    taranan = _arayuz_dosyalari()
    assert taranan
    for yol in taranan:
        metin = yol.read_text(encoding="utf-8")
        assert not re.search(r"https?://|(?<![:\w])//[\w.-]+\.\w", metin), yol.name
    yazi_tipleri = list((STATIK / "fonts").glob("*.woff2"))
    assert yazi_tipleri
    assert "SIL Open Font License" in (STATIK / "fonts" / "OFL.txt").read_text(encoding="utf-8")
    css = (STATIK / "site.css").read_text(encoding="utf-8")
    assert all(f"fonts/{yol.name}" in css for yol in yazi_tipleri)


def test_tam_sayfalar_base_sablonundan_turer_ve_style_kullanmaz() -> None:
    sayfalar = _tam_sayfalar()
    assert len(sayfalar) >= 12
    for yol in SABLONLAR.rglob("*.html"):
        metin = yol.read_text(encoding="utf-8")
        assert "<style" not in metin and "style=" not in metin, yol.name
    for yol in sayfalar:
        ilk_satir = yol.read_text(encoding="utf-8").lstrip().splitlines()[0]
        assert ilk_satir == '{% extends "basvurular/base.html" %}', yol.name


def test_yasak_gorsel_efektler_yok() -> None:
    for yol in _arayuz_dosyalari():
        metin = yol.read_text(encoding="utf-8").lower()
        for yasak in ("backdrop-filter", "linear-gradient", "radial-gradient", "uppercase"):
            assert yasak not in metin, f"{yol.name}: {yasak}"


@pytest.mark.django_db
def test_giris_sayfasi_stil_ve_tema_dosyalarini_yukler(client: Client) -> None:
    sayfa = client.get(reverse("giris")).content.decode()
    assert 'data-tema="koyu"' in sayfa
    assert "basvurular/site.css" in sayfa and "basvurular/tema.js" in sayfa


@pytest.mark.django_db
def test_komisyon_ozet_seridi_gercek_sayilari_gosterir(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    dagilim = {
        Basvuru.Durum.INCELEMEDE: 3,
        Basvuru.Durum.DUZELTME_BEKLIYOR: 2,
        Basvuru.Durum.ONAYLANDI: 1,
        Basvuru.Durum.STAJDA: 4,
        Basvuru.Durum.TASLAK: 5,
    }
    for durum, adet in dagilim.items():
        for _ in range(adet):
            Basvuru.objects.create(
                ogrenci=ogrenci, staj_turu=Basvuru.StajTuru.ZORUNLU_1, durum=durum
            )
    client.force_login(komisyon)
    yanit = client.get(reverse("komisyon"))
    ozet = {oge["durum"]: oge for oge in yanit.context["ozet"]}
    assert {durum: oge["sayi"] for durum, oge in ozet.items()} == {
        Basvuru.Durum.INCELEMEDE: 3,
        Basvuru.Durum.DUZELTME_BEKLIYOR: 2,
        Basvuru.Durum.ONAYLANDI: 1,
        Basvuru.Durum.STAJDA: 4,
        Basvuru.Durum.DEFTER_YUKLENDI: 0,
        Basvuru.Durum.TAMAMLANDI: 0,
    }
    assert ozet[Basvuru.Durum.INCELEMEDE]["secili"]
    sayfa = yanit.content.decode()
    for durum in ozet:
        assert f'href="?durum={durum}"' in sayfa
    assert re.search(r'aria-current="true">\s*<span class="ozet-etiket">.*?İncelemede', sayfa)

    suzulmus = client.get(reverse("komisyon"), {"durum": Basvuru.Durum.STAJDA})
    assert len(suzulmus.context["basvurular"]) == 4
    assert {b.durum for b in suzulmus.context["basvurular"]} == {Basvuru.Durum.STAJDA}
    assert {o["durum"] for o in suzulmus.context["ozet"] if o["secili"]} == {Basvuru.Durum.STAJDA}


@pytest.fixture
def ek1_basvurusu(ogrenci: Kullanici) -> Basvuru:
    basvuru = Basvuru.objects.create(
        ogrenci=ogrenci,
        staj_turu=Basvuru.StajTuru.ZORUNLU_1,
        durum=Basvuru.Durum.INCELEMEDE,
        firma_adi="Kuzey Yazılım",
        baslangic_tarihi=date(2026, 8, 3),
        bitis_tarihi=date(2026, 8, 28),
    )
    Ek1Formu.objects.create(
        basvuru=basvuru,
        ogrenci_no="202313709045",
        ad_soyad="Ayşe Yılmaz",
        tc_kimlik="10000000146",
        telefon="0532 123 45 67",
        firma_adi="Kuzey Yazılım",
        faaliyet_alani="Gömülü yazılım",
        firma_telefonu="0266 111 22 33",
        calisan_sayisi=5,
        muhendis_sayisi=2,
        baslangic=basvuru.baslangic_tarihi,
        bitis=basvuru.bitis_tarihi,
        yetkili_ad_soyad="Deniz Örnek",
        yetkili_unvan="Proje sorumlusu",
        yetkili_telefon="0266 444 55 66",
    )
    return basvuru


def test_evrak_numarasi_bicimi(ek1_basvurusu: Basvuru) -> None:
    yil = ek1_basvurusu.olusturma.year
    assert ek1_basvurusu.evrak_no == f"{yil}/{ek1_basvurusu.pk:04d}"
    assert re.fullmatch(r"\d{4}/\d{4,}", ek1_basvurusu.evrak_no)


@pytest.mark.django_db
def test_evrak_numarasi_liste_ve_ayrintida_gorunur(
    client: Client, ek1_basvurusu: Basvuru, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    no = ek1_basvurusu.evrak_no
    client.force_login(komisyon)
    assert no in client.get(reverse("komisyon")).content.decode()
    adres = reverse("komisyon_basvuru_ayrinti", args=[ek1_basvurusu.pk])
    assert no in client.get(adres).content.decode()
    client.force_login(ogrenci)
    assert no in client.get(reverse("basvurularim")).content.decode()
    ogrenci_sayfasi = client.get(reverse("basvuru_ayrinti", args=[ek1_basvurusu.pk]))
    assert no in ogrenci_sayfasi.content.decode()
    # İncelemedeki başvuru: 7 adımdan 1'i tamam.
    assert "<span>1</span><small>/7</small>" in ogrenci_sayfasi.content.decode()


@pytest.mark.django_db
def test_ek1_kagidi_gercek_alanlari_gosterir_kimlik_ve_telefon_yok(
    client: Client, ek1_basvurusu: Basvuru, komisyon: Kullanici
) -> None:
    client.force_login(komisyon)
    sayfa = client.get(
        reverse("komisyon_basvuru_ayrinti", args=[ek1_basvurusu.pk])
    ).content.decode()
    kagit = re.search(r'<figure class="kagit">.*?</figure>', sayfa, re.S).group(0)
    ek1 = ek1_basvurusu.ek1_formu
    for deger in (
        ek1.ad_soyad,
        ek1.ogrenci_no,
        ek1.firma_adi,
        ek1.faaliyet_alani,
        ek1.yetkili_ad_soyad,
        ek1.yetkili_unvan,
        "03.08.2026",
        "28.08.2026",
        f"Evrak no {ek1_basvurusu.evrak_no}",
    ):
        assert deger in kagit, deger
    for gizli in (
        ek1.tc_kimlik,
        ek1.maskeli_kimlik,
        ek1.telefon,
        ek1.firma_telefonu,
        ek1.yetkili_telefon,
    ):
        assert gizli not in kagit, gizli
    assert 'id="kalem"' in kagit


@pytest.mark.parametrize(
    ("durum", "biten"),
    [
        (Basvuru.Durum.TASLAK, 0),
        (Basvuru.Durum.INCELEMEDE, 1),
        (Basvuru.Durum.DUZELTME_BEKLIYOR, 1),
        (Basvuru.Durum.ONAYLANDI, 3),
        (Basvuru.Durum.BUROYA_GONDERILDI, 4),
        (Basvuru.Durum.STAJDA, 4),
        (Basvuru.Durum.DEFTER_YUKLENDI, 5),
        (Basvuru.Durum.SICIL_YUKLENDI, 6),
        (Basvuru.Durum.TAMAMLANDI, 7),
        (Basvuru.Durum.AKTARILDI, 7),
    ],
)
def test_adimlar_durumu_yedi_adima_esler(durum: str, biten: int) -> None:
    sonuc = adimlar(Basvuru(durum=durum))
    assert (sonuc["biten"], sonuc["toplam"]) == (biten, 7)
    haller = [adim["hal"] for adim in sonuc["liste"]]
    assert haller.count("bitti") == biten
    assert haller.count("simdi") == (0 if biten == 7 else 1)


def test_adimlar_her_durumu_tanir() -> None:
    from basvurular.templatetags.arayuz import _TAMAMLANAN

    assert set(_TAMAMLANAN) == set(Basvuru.Durum.values)


def test_is_gunu_cumartesi_ve_tatil_sayilmaz() -> None:
    # 03.08–28.08.2026: dört hafta, hafta içi 20 gün (cumartesi sayılmaz, K-07).
    assert is_gunu(date(2026, 8, 3), date(2026, 8, 28)) == 20
    assert is_gunu(None, date(2026, 8, 28)) == "—"
