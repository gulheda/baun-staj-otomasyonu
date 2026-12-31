import pytest

from staj_denetim.kurallar.kase import KaseOkumasi
from staj_denetim.kurallar.yetkili import madde_15, madde_16, madde_17, madde_18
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


KASE_YOK = KaseOkumasi.yok()
ISIM_KASESI = KaseOkumasi(var=True, metin="Örnek Kişi, Daire Başkanı")
EPOSTA_KASESI = KaseOkumasi(
    var=True, metin=None, epostalar=["@example.invalid", "a@example.invalid"]
)
FIRMA_TELEFONU = "0216 234 34 10"
FIRMA_KASESI = KaseOkumasi(var=True, metin=None, telefonlar=[FIRMA_TELEFONU])
YETKILI_KASESI = KaseOkumasi(var=True, metin=None, telefonlar=["612 1400", "0532 123 45 67"])


@pytest.mark.parametrize(
    ("deger", "karar"),
    [
        ("Daire Başkanı", Karar.DOGRU),
        ("Mühendis", Karar.DOGRU),
        ("Genel Müdür Yardımcısı", Karar.DOGRU),
        ("", Karar.YANLIS),
        (None, Karar.YANLIS),
        ("—", Karar.YANLIS),
    ],
)
def test_madde_16(deger: str | None, karar: Karar) -> None:
    sonuc = madde_16(deger)
    assert sonuc.madde == 16
    assert sonuc.karar is karar
    assert sonuc.kanit == {"deger": deger, "kase_istisnasi": False}


@pytest.mark.parametrize(
    ("deger", "kase", "karar", "istisna"),
    [
        ("", ISIM_KASESI, Karar.YANLIS, False),
        ("", EPOSTA_KASESI, Karar.DOGRU, True),
        ("a@example.invalid", KASE_YOK, Karar.DOGRU, False),
        ("a+b@mail.example.invalid", ISIM_KASESI, Karar.DOGRU, False),
        ("a@example", EPOSTA_KASESI, Karar.YANLIS, False),
        (" a@example.invalid", EPOSTA_KASESI, Karar.YANLIS, False),
        (None, KASE_YOK, Karar.YANLIS, False),
    ],
)
def test_madde_17(deger: str | None, kase: KaseOkumasi, karar: Karar, istisna: bool) -> None:
    sonuc = madde_17(deger, kase)
    assert sonuc.madde == 17
    assert sonuc.karar is karar
    assert sonuc.kanit["deger"] == deger
    assert sonuc.kanit["kase_istisnasi"] is istisna
    if istisna:
        assert "yetkili kaşesinde geçerli e-posta var (a@example.invalid)" in sonuc.gerekce


@pytest.mark.parametrize(
    ("deger", "kase", "firma_telefonu", "firma_kasesi", "karar", "istisna", "gerekce"),
    [
        ("10116", KASE_YOK, FIRMA_TELEFONU, KASE_YOK, Karar.DOGRU, False, FIRMA_TELEFONU),
        ("10116", KASE_YOK, "", FIRMA_KASESI, Karar.DOGRU, False, "Firma kaşesinde"),
        ("10116", KASE_YOK, "", KASE_YOK, Karar.YANLIS, False, "dahili numara için"),
        ("", ISIM_KASESI, "", KASE_YOK, Karar.YANLIS, False, "yetkili kaşesinde"),
        ("0532 123 45 67", KASE_YOK, "", KASE_YOK, Karar.DOGRU, False, "telefon biçimine uyuyor"),
        ("", YETKILI_KASESI, "", KASE_YOK, Karar.DOGRU, True, "0532 123 45 67"),
        ("", ISIM_KASESI, FIRMA_TELEFONU, FIRMA_KASESI, Karar.YANLIS, False, "yetkili kaşesinde"),
        ("dah. 10116", KASE_YOK, "612 1400", FIRMA_KASESI, Karar.DOGRU, False, "Firma kaşesinde"),
        ("ext 12", KASE_YOK, "612 1400 ve 444 1 234", KASE_YOK, Karar.DOGRU, False, "444 1 234"),
        ("10116", YETKILI_KASESI, "612 1400", KASE_YOK, Karar.YANLIS, False, "dahili numara için"),
        ("612 1400", YETKILI_KASESI, FIRMA_TELEFONU, KASE_YOK, Karar.YANLIS, False, "612 1400"),
        (
            "10116",
            KASE_YOK,
            None,
            FIRMA_KASESI.model_copy(update={"var": False}),
            Karar.YANLIS,
            False,
            "dahili numara için",
        ),
        (
            "0532 123 45 67 / 0216 234 34 10",
            KASE_YOK,
            None,
            KASE_YOK,
            Karar.DOGRU,
            False,
            "telefon biçimine uyuyor",
        ),
        (
            "0532 123 45 67 / 612 1400",
            KASE_YOK,
            None,
            KASE_YOK,
            Karar.YANLIS,
            False,
            "'612 1400' geçersiz",
        ),
        (
            "612 1400 / 0216 234 34 10 / 10116",
            KASE_YOK,
            FIRMA_TELEFONU,
            KASE_YOK,
            Karar.YANLIS,
            False,
            "'612 1400' geçersiz",
        ),
        (
            "0216 234 34 10 / 10116",
            KASE_YOK,
            FIRMA_TELEFONU,
            KASE_YOK,
            Karar.DOGRU,
            False,
            FIRMA_TELEFONU,
        ),
        (
            "0216 234 34 10 / 10116",
            KASE_YOK,
            None,
            FIRMA_KASESI,
            Karar.DOGRU,
            False,
            "Firma kaşesinde",
        ),
        (
            "0216 234 34 10 / 10116",
            KASE_YOK,
            None,
            KASE_YOK,
            Karar.YANLIS,
            False,
            "'10116' dahili numarası",
        ),
        (
            "",
            KaseOkumasi(var=True, metin=None, telefonlar=["10116"]),
            FIRMA_TELEFONU,
            FIRMA_KASESI,
            Karar.YANLIS,
            False,
            "yetkili kaşesinde geçerli telefon bulunamadı",
        ),
        (
            "",
            KaseOkumasi(var=True, metin=None, telefonlar=["0216 234 34 10"]),
            None,
            KASE_YOK,
            Karar.DOGRU,
            True,
            "0216 234 34 10",
        ),
        ("/", YETKILI_KASESI, None, KASE_YOK, Karar.YANLIS, False, "numara bulunamadı"),
    ],
)
def test_madde_18(
    deger: str | None,
    kase: KaseOkumasi,
    firma_telefonu: str | None,
    firma_kasesi: KaseOkumasi,
    karar: Karar,
    istisna: bool,
    gerekce: str,
) -> None:
    sonuc = madde_18(deger, kase, firma_telefonu, firma_kasesi)
    assert sonuc.madde == 18
    assert sonuc.karar is karar
    assert sonuc.kanit["deger"] == deger
    assert sonuc.kanit["kase_istisnasi"] is istisna
    assert gerekce.casefold() in sonuc.gerekce.casefold()


def test_madde_18_yurt_disi_stajinda_yabanci_numara_kabul() -> None:
    """W-41 Y2: yetkili telefonu +1 … de olabilir; dahili için yabancı firma numarası yeter."""
    yok = KaseOkumasi.yok()
    assert madde_18("+1 212 555 0100", yok, None, yok, "E").karar == Karar.DOGRU
    assert madde_18("+1 212 555 0100", yok, None, yok, "H").karar == Karar.YANLIS
    assert madde_18("1234", yok, "+49 30 1234567", yok, "E").karar == Karar.DOGRU
