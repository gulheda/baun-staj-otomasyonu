from datetime import date

import pytest

from staj_denetim.kurallar.tarihler import madde_12, madde_21, madde_26
from staj_denetim.sonuc import Karar, KararTuru


@pytest.mark.parametrize(
    ("ilk", "son", "karar"),
    [
        ("03.08.2026", "28.08.2026", Karar.DOGRU),
        ("3 Ağustos 26", "28/08/2026", Karar.DOGRU),
        ("28.08.2026", "03.08.2026", Karar.YANLIS),
        ("03.08.2026", "03.08.2026", Karar.YANLIS),
        ("31.02.2026", "28.08.2026", Karar.YANLIS),
        ("—", "28.08.2026", Karar.YANLIS),
        ("03.08.2026", "", Karar.YANLIS),
        ("03.08.2026", "2026-08-28", Karar.YANLIS),
    ],
)
def test_madde_12(ilk: str, son: str, karar: Karar) -> None:
    sonuc = madde_12(ilk, son)
    assert sonuc.madde == 12
    assert sonuc.karar is karar
    assert sonuc.karar_turu is KararTuru.KURAL
    assert sonuc.baslik == "Staj başlama ve bitiş tarihleri doğru girilmiş mi?"


@pytest.mark.parametrize(
    ("yukleme", "fark", "karar"),
    [
        (date(2026, 7, 5), 29, Karar.DOGRU),
        (date(2026, 7, 14), 20, Karar.DOGRU),
        (date(2026, 7, 15), 19, Karar.YANLIS),
        (date(2026, 7, 20), 14, Karar.YANLIS),
    ],
)
def test_madde_21_takvim_gunu(yukleme: date, fark: int, karar: Karar) -> None:
    sonuc = madde_21("01.07.2026", yukleme, "03.08.2026")
    assert sonuc.madde == 21
    assert sonuc.karar is karar
    assert sonuc.kanit["takvim_gunu"] == fark
    assert f"{fark} takvim günü" in sonuc.gerekce


@pytest.mark.parametrize("onay", ["", "31.06.2026", "10.07.2026"])
def test_madde_21_onay_gecersiz_veya_gec(onay: str) -> None:
    sonuc = madde_21(onay, date(2026, 7, 5), "03.08.2026")
    assert sonuc.karar is Karar.YANLIS
    assert "Onay tarihi" in sonuc.gerekce


def test_madde_21_yukleme_gunu_onay_ve_basvuru_penceresi_disinda_teslim() -> None:
    assert madde_21("20.07.26", date(2026, 7, 20), "10.08.26").karar is Karar.DOGRU


def test_madde_21_baslangic_okunamadi() -> None:
    sonuc = madde_21("01.07.2026", date(2026, 7, 5), "31.02.2026")
    assert sonuc.karar is Karar.BELIRSIZ
    assert sonuc.gerekce == "başlangıç okunamadı"


@pytest.mark.parametrize("alan", ["20", "20 gün", "20 iş günü", " 20 İŞ GÜNÜ "])
def test_madde_26_gecerli_ve_pazar_notu(alan: str) -> None:
    sonuc = madde_26("03.08.2026", "28.08.2026", alan, "H")
    assert sonuc.madde == 26
    assert sonuc.karar is Karar.DOGRU
    assert sonuc.kanit["is_gunu_cumartesili"] == 23
    assert sonuc.kanit["is_gunu_cumartesisiz"] == 20
    assert "20 iş günü" in sonuc.gerekce
    assert "08.08 cumartesi" in sonuc.gerekce
    assert "09.08 pazar" in sonuc.gerekce
    assert "30 Ağustos (Zafer Bayramı)" in sonuc.gerekce
    assert "pazara denk geliyor" in sonuc.gerekce


@pytest.mark.parametrize("alan", ["30", "", "—", "20 veya 30", "120 gün"])
def test_madde_26_gun_sayisi_alani(alan: str) -> None:
    sonuc = madde_26("03.08.2026", "28.08.2026", alan, "H")
    assert sonuc.karar is Karar.YANLIS
    assert "20 yazmalıdır" in sonuc.gerekce


def test_madde_26_fazla_is_gunu() -> None:
    sonuc = madde_26("20.07.2026", "21.08.2026", "20", "H")
    assert sonuc.karar is Karar.YANLIS
    assert "25 iş günü" in sonuc.gerekce
    assert "15.07 Demokrasi" not in sonuc.gerekce


def test_madde_26_guz_yariyili() -> None:
    sonuc = madde_26("21.09.2026", "13.10.2026", "20", "H")
    assert sonuc.karar is Karar.YANLIS
    assert sonuc.kanit["pencere_karari"] is Karar.YANLIS
    assert "14.09.2026" in sonuc.gerekce


@pytest.mark.parametrize(
    ("son", "secim", "dahil", "haric", "karar"),
    [
        ("24.08.2026", "E", 19, 16, Karar.YANLIS),
        ("25.08.2026", "Evet", 20, 17, Karar.DOGRU),
        ("25.08.2026", "Hayır", 20, 17, Karar.YANLIS),
    ],
)
def test_madde_26_cumartesi(son: str, secim: str, dahil: int, haric: int, karar: Karar) -> None:
    sonuc = madde_26("03.08.2026", son, "20", secim)
    assert sonuc.karar is karar
    assert sonuc.kanit["is_gunu_cumartesili"] == dahil
    assert sonuc.kanit["is_gunu_cumartesisiz"] == haric
    assert f"sayılırsa {dahil}, sayılmazsa {haric}" in sonuc.gerekce


def test_madde_26_pencere_sinirlari_ve_tatil() -> None:
    ilk = madde_26("15.07.2026", "12.08.2026", "20", "H")
    assert ilk.karar is Karar.DOGRU
    assert "15.07 Demokrasi ve Millî Birlik Günü" in ilk.gerekce
    assert madde_26("17.08.2026", "13.09.2026", "20", "H").karar is Karar.DOGRU
    assert madde_26("14.07.2026", "11.08.2026", "20", "H").karar is Karar.YANLIS
    assert madde_26("18.08.2026", "14.09.2026", "20", "H").karar is Karar.YANLIS


def test_madde_26_arife_ayari() -> None:
    args = ("15.06.2024", "12.07.2024", "20", "E")
    sonuc = madde_26(*args)
    assert sonuc.karar is Karar.DOGRU
    assert "15.06 Kurban Bayramı" in sonuc.gerekce
    assert "yarım gün" in sonuc.gerekce
    dahil = madde_26(*args, yarim_gun_sayilir=True)
    assert dahil.karar is Karar.YANLIS
    assert dahil.kanit["is_gunu_cumartesili"] == 21


@pytest.mark.parametrize(
    ("son", "alan", "karar"),
    [
        ("27.08.2027", "20", Karar.BELIRSIZ),
        ("27.08.2027", "30", Karar.YANLIS),
        ("26.08.2027", "20", Karar.YANLIS),
    ],
)
def test_madde_26_pencere_sonu_yayimlanmadi(son: str, alan: str, karar: Karar) -> None:
    sonuc = madde_26("02.08.2027", son, alan, "H")
    assert sonuc.karar is karar
    assert sonuc.kanit["pencere_karari"] is Karar.BELIRSIZ
    assert "takvim henüz yayımlanmadı" in sonuc.gerekce


def test_madde_26_eksik_veri() -> None:
    assert madde_26("", "28.08.2026", "20", "H").karar is Karar.BELIRSIZ
    assert madde_26("03.08.2026", "", "20", "H").karar is Karar.BELIRSIZ
    assert madde_26("14.07.2026", "", "20", "H").karar is Karar.YANLIS
    assert madde_26("03.08.2026", "", "30", "H").karar is Karar.YANLIS
    assert madde_26("01.08.2022", "26.08.2022", "20", "H").karar is Karar.BELIRSIZ


@pytest.mark.parametrize(
    ("ilk", "son", "karar", "gerekce"),
    [
        ("02.11.2026", "27.11.2026", Karar.DOGRU, "dönem stajı penceresinde"),
        # Sınır günleri: güz başlangıcı ve bahar finallerinin son günü dahil.
        ("14.09.2026", "09.10.2026", Karar.DOGRU, "dönem stajı penceresinde"),
        ("13.09.2026", "09.10.2026", Karar.YANLIS, "güz başlangıcından önce"),
        ("24.05.2027", "18.06.2027", Karar.DOGRU, "dönem stajı penceresinde"),
        ("25.05.2027", "19.06.2027", Karar.YANLIS, "bahar finalleri sonundan"),
        # K-A16: yarıyıl tatili şimdilik pencereye dahil.
        ("18.01.2027", "12.02.2027", Karar.DOGRU, "14.09.2026–18.06.2027"),
        ("03.08.2026", "28.08.2026", Karar.YANLIS, "bahar finalleri sonundan"),
        ("15.06.2026", "10.07.2026", Karar.YANLIS, "30.06.2026 bahar finalleri"),
        ("01.09.2026", "28.09.2026", Karar.YANLIS, "güz başlangıcından önce"),
        ("01.11.2027", "26.11.2027", Karar.BELIRSIZ, "dönem stajı takvimi bulunamadı"),
        ("07.11.2022", "02.12.2022", Karar.BELIRSIZ, "dönem stajı takvimi bulunamadı"),
    ],
)
def test_madde_26_donem_staji_penceresi(ilk: str, son: str, karar: Karar, gerekce: str) -> None:
    sonuc = madde_26(ilk, son, "20", "H", donem_staji=True)
    assert sonuc.karar is karar, sonuc.gerekce
    assert gerekce in sonuc.gerekce
    assert sonuc.kanit["donem_staji"] is True


def test_madde_26_yaz_staji_donem_tarihini_kabul_etmez() -> None:
    assert madde_26("02.11.2026", "27.11.2026", "20", "H").karar is Karar.YANLIS
    assert madde_26("03.08.2026", "28.08.2026", "20", "H").karar is Karar.DOGRU
    # Dönem stajında da 20 iş günü kuralı aynen geçerli.
    assert madde_26("02.11.2026", "30.11.2026", "20", "H", donem_staji=True).karar is Karar.YANLIS
