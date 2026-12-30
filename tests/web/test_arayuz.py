import re
from datetime import date, timedelta
from pathlib import Path

import pytest
from basvurular.models import Basvuru, Ek1Formu, Kullanici
from basvurular.templatetags.arayuz import adimlar, is_gunu
from django.test import Client
from django.urls import reverse
from django.utils import timezone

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
    # vendor/: olduğu gibi kopyalanmış üçüncü taraf kütüphane (three.js); ayrı testte denetlenir.
    return [
        yol
        for yol in [*SABLONLAR.rglob("*.html"), *STATIK.rglob("*.css"), *STATIK.rglob("*.js")]
        if STATIK / "vendor" not in yol.parents
    ]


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
    # W-27: gradyan yalnız sayfa zemininde (fuşya ışık ve ince ızgara); yazıda, düğmede, kartta yok.
    zemin = re.compile(r"^body(::before)? \{.*?\}", re.S | re.M)
    for yol in _arayuz_dosyalari():
        metin = yol.read_text(encoding="utf-8").lower()
        if yol.name == "site.css":
            assert len(zemin.findall(metin)) == 2
            metin = zemin.sub("", metin)
        for yasak in ("backdrop-filter", "linear-gradient", "radial-gradient", "uppercase"):
            assert yasak not in metin, f"{yol.name}: {yasak}"


def test_eski_kahve_krem_palet_kalmadi() -> None:
    # W-26: mor gece + mercan. Kâğıt nesnesinin kremi (--paper, kâğıt çizimleri) bu listede yok.
    eski = ("#0f0d0b", "#12100e", "#1d1915", "#27221c", "#e6d3ad", "#efdfbf", "#dcc595", "#ece6dc",
            "#b4aca1", "#8b8379", "#1c1813", "#a98b63", "#b89a70", "#bdb5aa", "#1a1713", "#120b01")
    for yol in _arayuz_dosyalari():
        metin = yol.read_text(encoding="utf-8").lower()
        assert not [h for h in eski if h in metin], yol.name


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("rol", "adres", "baglantilar"),
    [
        (Kullanici.Rol.OGRENCI, "basvurularim", ["basvurularim", "basvuru_yeni"]),
        (
            Kullanici.Rol.KOMISYON,
            "ana_masa",
            ["ana_masa", "komisyon", "buro_secim", "komisyon_sorulari", "aktar_secim",
             "admin:basvurular_bildirim_tercihi"],
        ),
        (Kullanici.Rol.YONETICI, "komisyon", ["komisyon"]),
    ],
)
def test_ust_cubukta_rolun_baglantilari_ve_gecerli_sayfa(
    client: Client, rol: str, adres: str, baglantilar: list[str]
) -> None:
    client.force_login(Kullanici.objects.create_user("kisi@ornek.test", rol=rol))
    sayfa = client.get(reverse(adres)).content.decode()
    assert "<aside" not in sayfa and 'class="cubuk"' in sayfa
    gezinme = re.search(r'<nav class="ust-gezinme".*?</nav>', sayfa, re.S)[0]
    # K-38: öğrenci menüsünde "Staj bilgileri"; komisyonda kişi menüsünde.
    beklenen = baglantilar + (["bilgi"] if rol == Kullanici.Rol.OGRENCI else [])
    assert re.findall(r'<a href="([^"]+)"', gezinme) == [reverse(ad) for ad in beklenen]
    assert re.findall(r'href="([^"]+)" aria-current="page"', gezinme) == [reverse(adres)]
    # Kişi menüsü: Soru sor, Aydınlatma metni, Çıkış; dar ekranda tek "Menü" düğmesi.
    kisi = re.search(r'<div class="kisi-menu".*?</form>', sayfa, re.S)[0]
    for parca in (reverse("soru_sor"), reverse("aydinlatma_metni"), f'action="{reverse("cikis")}"'):
        assert parca in kisi
    assert (reverse("bilgi") in kisi) is (rol != Kullanici.Rol.OGRENCI)
    assert 'class="menu-dugmesi" aria-controls="cubuk-panel" aria-expanded="false"' in sayfa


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
    # İncelemedeki başvuru: 7 adımdan 1'i tamam, şu an 2. adım (W-19 masası).
    assert "7 adımdan 1 tamam" in ogrenci_sayfasi.content.decode()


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
    def basvuru(ilk: date | None, tur: str = Basvuru.StajTuru.ZORUNLU_1) -> Basvuru:
        return Basvuru(staj_turu=tur, baslangic_tarihi=ilk, bitis_tarihi=date(2026, 8, 28))

    assert is_gunu(basvuru(date(2026, 8, 3))) == 20
    assert is_gunu(basvuru(None)) == "—"
    # EK-1 formu olmayan dönem stajında işaretli gün yoktur.
    assert is_gunu(basvuru(date(2026, 8, 3), Basvuru.StajTuru.DONEM)) == 0


# ── W-13: staj takvimi, yol çizgisi, hareket kuralları ──


def _stajyer(
    ogrenci: Kullanici, durum: str, ilk: date | None, son: date | None, firma: str = "Ege Veri"
) -> Basvuru:
    return Basvuru.objects.create(
        ogrenci=ogrenci,
        staj_turu=Basvuru.StajTuru.ZORUNLU_1,
        durum=durum,
        firma_adi=firma,
        baslangic_tarihi=ilk,
        bitis_tarihi=son,
    )


@pytest.mark.django_db
def test_staj_takvimi_yalniz_tarihli_ve_ilgili_durumlar(ogrenci: Kullanici) -> None:
    from basvurular.komisyon import staj_takvimi

    D = Basvuru.Durum
    stajda = _stajyer(ogrenci, D.STAJDA, date(2026, 7, 1), date(2026, 7, 31))
    onayli = _stajyer(ogrenci, D.ONAYLANDI, date(2026, 8, 3), date(2026, 8, 28), "Ada Oyun")
    buro = _stajyer(ogrenci, D.BUROYA_GONDERILDI, date(2026, 9, 1), date(2026, 9, 30))
    _stajyer(ogrenci, D.STAJDA, None, None)  # tarihsiz: hata vermez, görünmez
    _stajyer(ogrenci, D.INCELEMEDE, date(2026, 7, 1), date(2026, 7, 31))
    _stajyer(ogrenci, D.TAMAMLANDI, date(2026, 7, 1), date(2026, 7, 31))

    takvim = staj_takvimi(date(2026, 7, 16))
    assert [s["basvuru"] for s in takvim["satirlar"]] == [stajda, onayli, buro]
    assert (takvim["toplam"], takvim["fazla"]) == (3, 0)
    assert [a["ad"] for a in takvim["aylar"]] == ["Temmuz", "Ağustos", "Eylül"]
    ilk = takvim["satirlar"][0]
    # 1 Tem–30 Eyl = 92 gün; temmuz 31 gün; 16 Tem'de 31 günün 15'i geçti.
    assert (ilk["x"], ilk["genislik"]) == ("0.000", f"{31 / 92 * 100:.3f}")
    assert ilk["gecen"] == f"{15 / 31 * 100:.3f}"
    assert takvim["satirlar"][1]["gecen"] == "0.000"
    assert takvim["bugun"]["etiket"] == "Bugün · 16 Tem"
    # Kayıtlar pencerede ama bugün eksenin dışında: bugün çizgisi yok.
    assert staj_takvimi(date(2026, 11, 15))["bugun"] is None


@pytest.mark.django_db
def test_staj_takvimi_ek1_tarihini_tercih_eder(ek1_basvurusu: Basvuru) -> None:
    from basvurular.komisyon import staj_takvimi

    # Başvurudaki tarih farklı: EK-1'deki tarih kazanır.
    Basvuru.objects.filter(pk=ek1_basvurusu.pk).update(
        durum=Basvuru.Durum.STAJDA,
        baslangic_tarihi=date(2026, 9, 7),
        bitis_tarihi=date(2026, 10, 2),
        firma_adi="Başka Firma",
    )
    satir = staj_takvimi(date(2026, 8, 10))["satirlar"][0]
    assert (satir["ilk"], satir["son"], satir["ad"], satir["firma"]) == (
        date(2026, 8, 3), date(2026, 8, 28), "Ayşe Yılmaz", "Kuzey Yazılım"
    )
    # EK-1 tarihi yoksa başvurudaki tarihe düşülür.
    Ek1Formu.objects.filter(basvuru=ek1_basvurusu).update(baslangic=None, bitis=None)
    satir = staj_takvimi(date(2026, 8, 10))["satirlar"][0]
    assert (satir["ilk"], satir["son"]) == (date(2026, 9, 7), date(2026, 10, 2))


@pytest.mark.django_db
def test_staj_takvimi_on_iki_sinir_ve_fazlasi(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    bugun = timezone.localdate()
    for gun in range(15):
        ilk = bugun + timedelta(days=gun)
        # Sığmayan son üçün ikisi onaylı: "+3" bağlantısı onaylılar süzgeciyle açılır.
        durum = Basvuru.Durum.ONAYLANDI if gun in (12, 14) else Basvuru.Durum.STAJDA
        _stajyer(ogrenci, durum, ilk, ilk + timedelta(days=30))
    client.force_login(komisyon)
    yanit = client.get(reverse("komisyon"))
    takvim = yanit.context["takvim"]
    assert (len(takvim["satirlar"]), takvim["toplam"], takvim["fazla"]) == (12, 15, 3)
    sayfa = yanit.content.decode()
    assert sayfa.count('class="t-satir"') == 12
    assert '<a class="takvim-fazla" href="?durum=ONAYLANDI">+3 başvuru daha</a>' in sayfa
    # Bağlantının açtığı liste, çizelgeye sığmayan onaylı başvuruları gösterir.
    liste = client.get(reverse("komisyon"), {"durum": "ONAYLANDI"}).context["basvurular"]
    assert len(liste) == 2


@pytest.mark.django_db
def test_staj_takvimi_bos_durum(client: Client, komisyon: Kullanici) -> None:
    client.force_login(komisyon)
    sayfa = client.get(reverse("komisyon")).content.decode()
    assert 'class="takvim-bos"' in sayfa and "t-satir" not in sayfa


@pytest.mark.parametrize(
    ("durum", "simdi", "oran", "sorun"),
    [
        (Basvuru.Durum.TASLAK, 0, 0, False),
        (Basvuru.Durum.DUZELTME_BEKLIYOR, 1, 14, True),
        (Basvuru.Durum.INCELEMEDE, 1, 14, False),
        (Basvuru.Durum.ONAYLANDI, 3, 43, False),
        (Basvuru.Durum.STAJDA, 4, 57, False),
        (Basvuru.Durum.DEFTER_DUZELTME, 5, 71, True),
        (Basvuru.Durum.SICIL_YUKLENDI, 6, 86, False),
        (Basvuru.Durum.TAMAMLANDI, None, 100, False),
    ],
)
def test_yol_cizgisi_dogru_adim_ve_oran(
    durum: str, simdi: int | None, oran: int, sorun: bool
) -> None:
    sonuc = adimlar(Basvuru(durum=durum))
    haller = [a["hal"] for a in sonuc["liste"]]
    assert (haller.index("simdi") if "simdi" in haller else None) == simdi
    assert (sonuc["oran"], sonuc["sorun"]) == (oran, sorun)
    assert bool(sonuc["metin"]) == (simdi is not None)


@pytest.mark.django_db
def test_ogrenci_ayrintisinda_ve_listede_yol_cizgisi(
    client: Client, ogrenci: Kullanici, ek1_basvurusu: Basvuru
) -> None:
    client.force_login(ogrenci)
    sayfa = client.get(reverse("basvuru_ayrinti", args=[ek1_basvurusu.pk])).content.decode()
    # W-27: adımlar masada her zaman görünen dikey liste (ayrı pencere yok).
    yol = re.search(r'<ol class="om-adimlar.*?</ol>', sayfa, re.S).group(0)
    assert yol.count('class="om-adim bitti"') == 1
    simdiki = r'om-adim simdi" aria-current="step">.*?Komisyon incelemesi.*?om-adim-not'
    assert re.search(simdiki, yol, re.S)
    liste = client.get(reverse("basvurularim")).content.decode()
    assert 'class="om-adimlar' in liste and 'id="om-baslik"' in liste


def _css() -> str:
    return re.sub(r"/\*.*?\*/", "", (STATIK / "site.css").read_text(encoding="utf-8"), flags=re.S)


def test_hareket_kurallari_statik_tarama() -> None:
    css = _css()
    assert "@view-transition" in css and "prefers-reduced-motion: reduce" in css
    assert "infinite" not in css
    assert "infinite" not in (STATIK / "hareket.js").read_text(encoding="utf-8")
    yasak = re.compile(
        r"(?<![\w-])(width|height|top|left|right|bottom|margin[\w-]*|inset)(?![\w-])"
    )
    for blok in re.findall(r"@keyframes[^{]+\{((?:[^{}]*\{[^}]*\})*)\s*\}", css):
        ozellikler = re.findall(r"([\w-]+)\s*:", blok)
        assert not any(yasak.fullmatch(o) for o in ozellikler), blok
    for deger in re.findall(r"transition(?:-property)?\s*:\s*([^;}]+)", css):
        assert not yasak.search(deger), deger
    assert "cubic-bezier(0.22, 1, 0.36, 1)" in css
    assert not re.search(r"cubic-bezier\((?!0\.22, 1, 0\.36, 1\))", css)


def test_acilis_hareketleri_yalniz_js_sinifi_altinda() -> None:
    # JS yoksa .acilis sınıfı eklenmez: hiçbir açılış animasyonu çalışmaz, sayfa son durumda.
    govde = re.sub(r"@keyframes[^{]+\{(?:[^{}]*\{[^}]*\})*\s*\}", "", _css())
    for secici, kurallar in re.findall(r"([^{}]+)\{([^{}]*)\}", govde):
        if re.search(r"(?<![\w-])animation(-name)?\s*:", kurallar) and "none" not in kurallar:
            for parca in secici.split(","):
                # .acilis: ilk yükleme açılışı; .js: yalnız JS'in eklediği tik çizimi.
                assert parca.strip().startswith(("::view-transition", ".acilis", ".js ")), parca


@pytest.mark.django_db
def test_js_kapaliyken_rakam_ve_cubuklar_son_durumda(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    ay_basi = timezone.localdate().replace(day=1)
    ay_sonu = (ay_basi + timedelta(days=31)).replace(day=1) - timedelta(days=1)
    for _ in range(3):
        _stajyer(ogrenci, Basvuru.Durum.STAJDA, ay_basi, ay_sonu)
    _stajyer(ogrenci, Basvuru.Durum.INCELEMEDE, None, None)
    client.force_login(komisyon)
    sayfa = client.get(reverse("komisyon")).content.decode()
    assert '<span class="ozet-sayi" data-say>3</span>' in sayfa
    assert 'class="ozet-pay-dolu" width="75.0%"' in sayfa
    assert 'class="ozet-pay-dolu" width="25.0%"' in sayfa
    assert re.search(r'class="t-cubuk" x="0\.000%" y="32" width="100\.000%"', sayfa)


@pytest.mark.django_db
def test_staj_takvimi_uc_ve_eski_tarihleri_cokmeden_disarida_birakir(ogrenci: Kullanici) -> None:
    from basvurular.komisyon import staj_takvimi

    D = Basvuru.Durum
    gecerli = _stajyer(ogrenci, D.STAJDA, date(2026, 12, 1), date(2027, 1, 15))
    _stajyer(ogrenci, D.STAJDA, date(2026, 12, 1), date(9999, 12, 31))  # yazım hatası
    _stajyer(ogrenci, D.ONAYLANDI, date(2206, 7, 1), date(2206, 7, 31))  # yazım hatası
    _stajyer(ogrenci, D.STAJDA, date(26, 7, 1), date(2026, 12, 1))  # 0026
    _stajyer(ogrenci, D.STAJDA, date(2026, 7, 1), date(2026, 10, 25))  # 61 gün önce bitti
    _stajyer(ogrenci, D.ONAYLANDI, date(2027, 12, 26), date(2028, 1, 20))  # 365 günden sonra
    sinirda = _stajyer(ogrenci, D.STAJDA, date(2026, 9, 1), date(2026, 10, 26))  # tam 60 gün
    takvim = staj_takvimi(date(2026, 12, 25))
    assert [s["basvuru"] for s in takvim["satirlar"]] == [sinirda, gecerli]
    assert takvim["toplam"] == 2


@pytest.mark.django_db
def test_staj_takvimi_baslangica_gore_sirali_ve_yil_asan_eksen(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, monkeypatch: pytest.MonkeyPatch
) -> None:
    from basvurular.komisyon import staj_takvimi

    D = Basvuru.Durum
    gec = _stajyer(ogrenci, D.ONAYLANDI, date(2027, 2, 1), date(2027, 3, 5))
    erken = _stajyer(ogrenci, D.STAJDA, date(2026, 11, 23), date(2027, 1, 1))
    takvim = staj_takvimi(date(2026, 12, 25))
    assert [s["basvuru"] for s in takvim["satirlar"]] == [erken, gec]
    assert takvim["aralik"] == "Kasım 2026 – Mart 2027"
    monkeypatch.setattr("basvurular.komisyon.timezone.localdate", lambda: date(2026, 12, 25))
    client.force_login(komisyon)
    sayfa = client.get(reverse("komisyon")).content.decode()
    assert "Kasım 2026 – Mart 2027 · 2 başvuru" in sayfa


@pytest.mark.django_db
def test_staj_takvimi_secilen_durumla_suzulur(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    bugun = timezone.localdate()
    stajda = _stajyer(ogrenci, Basvuru.Durum.STAJDA, bugun, bugun + timedelta(days=30))
    incelemede = _stajyer(ogrenci, Basvuru.Durum.INCELEMEDE, bugun, bugun + timedelta(days=30))
    client.force_login(komisyon)

    def satirlar(**sorgu: str) -> list[Basvuru]:
        takvim = client.get(reverse("komisyon"), sorgu).context["takvim"]
        return [s["basvuru"] for s in takvim["satirlar"]]

    assert satirlar() == [stajda]  # süzgeç seçilmeden genel takvim
    assert satirlar(durum="INCELEMEDE") == [incelemede]
    # Seçilen durumda tarihli başvuru yoksa takvim bölümü hiç çizilmez.
    sayfa = client.get(reverse("komisyon"), {"durum": "TAMAMLANDI"}).content.decode()
    assert 'class="kart takvim"' not in sayfa
