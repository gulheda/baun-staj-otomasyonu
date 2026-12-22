from datetime import date

import pytest
from conftest import sentetik_tc

from staj_denetim.dogrulayicilar import (
    TarihSonucu,
    ad_soyad_gecerli,
    bos_mu,
    dahili_mi,
    eh_coz,
    eposta_gecerli,
    ogrenci_no_gecerli,
    tarih_coz,
    tc_kimlik_gecerli,
    telefon_normallestir,
    telefon_turu,
    telefonlari_ayir,
)


@pytest.mark.parametrize("deger", [None, "", " \t\n ", "-", "—", "  YOK "])
def test_bos_degerler(deger: str | None) -> None:
    assert bos_mu(deger)


@pytest.mark.parametrize("deger", ["0", "Yoktur A.Ş.", "–", "--"])
def test_dolu_degerler(deger: str) -> None:
    assert not bos_mu(deger)


@pytest.mark.parametrize(
    ("deger", "beklenen"),
    [
        (" E ", True),
        ("eVeT", True),
        ("h", False),
        ("  HAYIR ", False),
        ("Hayır", False),
        (None, None),
        ("—", None),
        ("E/H", None),
        ("X", None),
    ],
)
def test_eh_coz(deger: str | None, beklenen: bool | None) -> None:
    assert eh_coz(deger) is beklenen


@pytest.mark.parametrize(
    "deger",
    [
        "03.08.2026",
        "03/08/2026",
        "03-08-2026",
        "3 Ağustos 2026",
        "3 ağustos 2026",
        " 3  ağustos  2026 ",
        "03 / 08 / 2026",
    ],
)
def test_tarih_bicimleri(deger: str) -> None:
    assert tarih_coz(deger) == TarihSonucu(tarih=date(2026, 8, 3))


@pytest.mark.parametrize(
    ("deger", "beklenen"),
    [
        ("29 ŞUBAT 2024", date(2024, 2, 29)),
        ("3 EKİM 2026", date(2026, 10, 3)),
        ("3 KASIM 2026", date(2026, 11, 3)),
    ],
)
def test_tarih_turkce_ay_adlari(deger: str, beklenen: date) -> None:
    assert tarih_coz(deger) == TarihSonucu(tarih=beklenen)


@pytest.mark.parametrize(
    "deger",
    [
        "00.08.2026",
        "01.13.2026",
        "01.01.0000",
        "2026-08-03",
        "3 August 2026",
        "03.08/2026",
        "03.08.026",
        "03.08.6",
        "—",
        None,
    ],
)
def test_hatali_tarih(deger: str | None) -> None:
    sonuc = tarih_coz(deger)
    assert sonuc.tarih is None
    assert sonuc.hata
    assert not sonuc.belirsiz


@pytest.mark.parametrize("deger", ["31.02.2027", "31.02.27", "29.02.2027"])
def test_takvimde_olmayan_tarih(deger: str) -> None:
    sonuc = tarih_coz(deger)
    assert sonuc.tarih is None
    assert sonuc.hata and "takvimde yok" in sonuc.hata
    assert not sonuc.belirsiz


@pytest.mark.parametrize(
    ("deger", "beklenen"),
    [
        ("03.08.26", date(2026, 8, 3)),
        ("3 ağustos 26", date(2026, 8, 3)),
        ("29.02.00", date(2000, 2, 29)),
    ],
)
def test_iki_haneli_yil_20yy_olarak_okunur(deger: str, beklenen: date) -> None:
    assert tarih_coz(deger) == TarihSonucu(tarih=beklenen, belirsiz=False)


@pytest.mark.parametrize("deger", ["a@example.invalid", "a+b@mail.example.invalid"])
def test_gecerli_eposta(deger: str) -> None:
    assert eposta_gecerli(deger)


@pytest.mark.parametrize(
    "deger",
    [
        None,
        "—",
        "@example.invalid",
        "a@example",
        "a@@example.invalid",
        "a.example.invalid",
        "a b@example.invalid",
        " a@example.invalid",
        "a@example.invalid\t",
    ],
)
def test_gecersiz_eposta(deger: str | None) -> None:
    assert not eposta_gecerli(deger)


@pytest.mark.parametrize(
    ("deger", "beklenen"),
    [
        ("+90 (532) 123-45.67", "5321234567"),
        ("90 532 123 45 67", "5321234567"),
        ("0532 123 45 67", "5321234567"),
        ("444 1 234", "4441234"),
        (None, ""),
    ],
)
def test_telefon_normallestir(deger: str | None, beklenen: str) -> None:
    assert telefon_normallestir(deger) == beklenen


@pytest.mark.parametrize(
    ("deger", "beklenen"),
    [
        ("0850 222 07 24", "850"),
        ("+90 216 234 3410", "sabit"),
        ("444 1 234", "444"),
        ("0532 123 45 67", "cep"),
        ("612 1400", "gecersiz"),
        ("444 1 23A", "gecersiz"),
        ("0850 222 07 2", "gecersiz"),
        ("٠٥٣٢ ١٢٣ ٤٥ ٦٧", "gecersiz"),
        (None, "gecersiz"),
    ],
)
def test_telefon_turu(deger: str | None, beklenen: str) -> None:
    assert telefon_turu(deger) == beklenen


@pytest.mark.parametrize(
    ("deger", "beklenen"),
    [
        (None, []),
        (" / , ; veya ve ", []),
        (
            " / 10116, 0203; 612 1400 VEYA 444 1 234 Ve 0850 222 07 24 / ",
            ["10116", "0203", "612 1400", "444 1 234", "0850 222 07 24"],
        ),
        ("deneme veya telefon", ["deneme", "telefon"]),
        ("çevre, veyaş", ["çevre", "veyaş"]),
    ],
)
def test_telefonlari_ayir(deger: str | None, beklenen: list[str]) -> None:
    assert telefonlari_ayir(deger) == beklenen


@pytest.mark.parametrize(
    "deger", ["12", "10116", "000123", "90", "02", "DAHİLİ 10116", "dah. (12-34)", "Ext: 123456"]
)
def test_gecerli_dahili(deger: str) -> None:
    assert dahili_mi(deger)


@pytest.mark.parametrize(
    "deger", [None, "", "—", "1", "1234567", "612 1400", "+90 12", "dah. 12A", "dahili", "١٢٣"]
)
def test_gecersiz_dahili(deger: str | None) -> None:
    assert not dahili_mi(deger)


def test_tc_kimlik_dogrulayicisi() -> None:
    tc = sentetik_tc()
    assert tc_kimlik_gecerli(tc)
    assert tc_kimlik_gecerli(f"  {tc} / Türk  ")
    assert tc_kimlik_gecerli(f"{tc} / T.C.")
    assert not tc_kimlik_gecerli(f"{tc} /")
    assert not tc_kimlik_gecerli(tc[:-1])
    assert not tc_kimlik_gecerli(sentetik_tc("01"))
    assert not tc_kimlik_gecerli(f"{tc[:-1]}{(int(tc[-1]) + 1) % 10}")
    assert not tc_kimlik_gecerli(None)


def test_ogrenci_no_dogrulayicisi() -> None:
    bugun = date(2026, 12, 17)
    gecerli, gerekce = ogrenci_no_gecerli("202313709045", bugun)
    assert gecerli and "2023" in gerekce
    gecerli, gerekce = ogrenci_no_gecerli(None, bugun)
    assert not gecerli and "alan boş" in gerekce


def test_ad_soyad_dogrulayicisi() -> None:
    assert ad_soyad_gecerli(" ÖRNEK  KİŞİ ")[0]
    assert ad_soyad_gecerli("H. Alper Yılmaz", unvan_izinli=True)[0]
    assert not ad_soyad_gecerli("H. Alper Yılmaz")[0]
    assert not ad_soyad_gecerli("H. A.", unvan_izinli=True)[0]
