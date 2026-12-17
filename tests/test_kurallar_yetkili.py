import pytest

from staj_denetim.kurallar.yetkili import madde_15
from staj_denetim.sonuc import Karar


@pytest.mark.parametrize(
    ("deger", "karar", "gerekce"),
    [
        ("Doç. Dr. Hüseyin Güneş", Karar.DOGRU, "yazım koşullarına uyuyor"),
        ("H. Alper Yılmaz", Karar.DOGRU, "yazım koşullarına uyuyor"),
        ("  MAK.  MÜH.  ÖRNEK  KİŞİ  ", Karar.DOGRU, "yazım koşullarına uyuyor"),
        ("Dr.", Karar.YANLIS, "en az iki sözcük"),
        ("H. A.", Karar.YANLIS, "yalnızca baş harflerden oluşamaz"),
        ("Dr. Örnek-Kişi Örnek", Karar.YANLIS, "yalnızca harf"),
        ("Dr. Örnek'kişi Örnek", Karar.YANLIS, "yalnızca harf"),
        ("  —  ", Karar.YANLIS, "alan boş"),
    ],
)
def test_madde_15(deger: str, karar: Karar, gerekce: str) -> None:
    sonuc = madde_15(deger)
    assert sonuc.madde == 15
    assert sonuc.karar is karar
    assert gerekce in sonuc.gerekce


@pytest.mark.parametrize(
    "unvan", ["Prof. Dr.", "Doç. Dr.", "Dr.", "Öğr. Gör.", "Arş. Gör.", "Av.", "Müh.", "Mak. Müh."]
)
def test_yetkili_unvanlari(unvan: str) -> None:
    assert madde_15(f"{unvan} Örnek Kişi").karar is Karar.DOGRU
