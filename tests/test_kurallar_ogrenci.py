from datetime import date
from importlib.resources import files

import pytest
import yaml
from conftest import sentetik_tc

from staj_denetim.kurallar.ogrenci import madde_1, madde_2, madde_3, madde_4
from staj_denetim.kurallar.secimler import madde_11, madde_13, madde_14
from staj_denetim.kurallar.temel import sonuc
from staj_denetim.kurallar.yetkili import madde_15
from staj_denetim.sonuc import Karar

_BUGUN = date(2026, 12, 17)
_EPOSTA = "ogrenci@example.invalid"
_CEP = "0532 123 45 67"


@pytest.mark.parametrize(
    ("deger", "karar", "gerekce"),
    [
        ("202313709045", Karar.DOGRU, "2023"),
        (" 201513709000 ", Karar.DOGRU, "2015"),
        (f"{_BUGUN.year}13709000", Karar.DOGRU, str(_BUGUN.year)),
        ("201213709045", Karar.YANLIS, "2015'ten önce"),
        ("20231370904", Karar.YANLIS, "11 hane"),
        ("202323709045", Karar.YANLIS, "kod"),
        (f"{_BUGUN.year + 1}13709000", Karar.YANLIS, "aşamaz"),
        ("2023 13709045", Karar.YANLIS, "rakam"),
        ("  yok ", Karar.YANLIS, "alan boş"),
    ],
)
def test_madde_1(deger: str, karar: Karar, gerekce: str) -> None:
    sonuc = madde_1(deger, _BUGUN)
    assert sonuc.madde == 1
    assert sonuc.karar is karar
    assert gerekce in sonuc.gerekce


@pytest.mark.parametrize(
    ("deger", "karar", "gerekce"),
    [
        ("Ayşe Yılmaz", Karar.DOGRU, "yazım koşullarına uyuyor"),
        ("Çağrı Öztürk Şen", Karar.DOGRU, "yazım koşullarına uyuyor"),
        ("  ÖRNEK  KİŞİ  ", Karar.DOGRU, "yazım koşullarına uyuyor"),
        ("Ayşe", Karar.YANLIS, "en az iki sözcük"),
        ("A Yılmaz", Karar.YANLIS, "en az iki harf"),
        ("Ayşe Yılmaz2", Karar.YANLIS, "yalnızca harf"),
        ("Örnek-Kişi Örnek", Karar.YANLIS, "yalnızca harf"),
        ("Örnek'kişi Örnek", Karar.YANLIS, "yalnızca harf"),
        ("H. Alper Yılmaz", Karar.YANLIS, "yalnızca harf"),
        ("—", Karar.YANLIS, "alan boş"),
    ],
)
def test_madde_2(deger: str, karar: Karar, gerekce: str) -> None:
    sonuc = madde_2(deger)
    assert sonuc.madde == 2
    assert sonuc.karar is karar
    assert gerekce in sonuc.gerekce


@pytest.mark.parametrize(
    ("on_ek", "ek", "uyruk"),
    [
        ("10", "", None),
        ("10", " / T.C.", ""),
        ("10", " / Türk", "—"),
        ("10", "/ türk", None),
        ("10", "/ T.C", None),
        ("10", "/ t . c .", None),
        ("10", "/ TC", None),
        ("10", "/ TÜRKİYE .", None),
        ("10", "/ TÜRKıYE", None),
        ("10", "/ tr.", None),
        ("99", "", "  TÜRK  "),
    ],
)
def test_madde_3_dogru(on_ek: str, ek: str, uyruk: str | None) -> None:
    sonuc = madde_3(f"  {sentetik_tc(on_ek)}{ek}  ", uyruk)
    assert sonuc.madde == 3
    assert sonuc.karar is Karar.DOGRU
    assert "geçerli" in sonuc.gerekce


@pytest.mark.parametrize("ek", ["12345678901", "Türk vatandaşı", "T.C. / Türk", "Türk.."])
def test_madde_3_gecersiz_uyruk_ekini_bildirir(ek: str) -> None:
    sonuc = madde_3(f"{sentetik_tc()}/ {ek}", None)
    assert sonuc.karar is Karar.YANLIS
    assert ek in sonuc.gerekce


@pytest.mark.parametrize("uyruk", [None, "", "  YOK  "])
def test_madde_3_yabanci_kimlikte_uyruk_zorunlu(uyruk: str | None) -> None:
    sonuc = madde_3(sentetik_tc("99"), uyruk)
    assert sonuc.karar is Karar.YANLIS
    assert "uyruk yazılmamış (alan boş)" in sonuc.gerekce


@pytest.mark.parametrize("hane", [10, 11])
def test_madde_3_dogrulama_hanesi_bozuk(hane: int) -> None:
    tc = sentetik_tc()
    sira = hane - 1
    bozuk_tc = f"{tc[:sira]}{(int(tc[sira]) + 1) % 10}{tc[hane:]}"

    sonuc = madde_3(bozuk_tc, None)
    assert sonuc.karar is Karar.YANLIS
    assert f"{hane}. hanesi" in sonuc.gerekce


def test_madde_3_kimlik_alani_bos() -> None:
    sonuc = madde_3("—", None)
    assert sonuc.karar is Karar.YANLIS
    assert "alan boş" in sonuc.gerekce


@pytest.mark.parametrize(
    ("eposta", "telefon", "karar", "gerekce"),
    [
        (_EPOSTA, _CEP, Karar.DOGRU, "beklenen biçime uyuyor"),
        ("o+rnek@example.invalid", " +90 (532) 123-45.67 ", Karar.DOGRU, "beklenen biçime uyuyor"),
        (_EPOSTA, "90 532 123 45 67", Karar.DOGRU, "beklenen biçime uyuyor"),
        (_EPOSTA, None, Karar.YANLIS, "telefon yazılmamış (alan boş)"),
        (_EPOSTA, "0216 234 34 10", Karar.YANLIS, "Sabit hat"),
        (_EPOSTA, "0850 222 07 24", Karar.YANLIS, "cep telefonu olmalıdır"),
        ("  YOK ", _CEP, Karar.YANLIS, "E-posta yazılmamış (alan boş)"),
        ("ogrenci@example", _CEP, Karar.YANLIS, "E-posta adresi beklenen biçime uymuyor"),
    ],
)
def test_madde_4(eposta: str, telefon: str | None, karar: Karar, gerekce: str) -> None:
    sonuc = madde_4(eposta, telefon)
    assert sonuc.madde == 4
    assert sonuc.karar is karar
    assert gerekce in sonuc.gerekce


def test_kural_basliklari_ve_karar_turleri_yaml_dosyasindan_gelir() -> None:
    kaynak = files("staj_denetim").joinpath("veri", "ek1_kurallar.yaml")
    with kaynak.open(encoding="utf-8") as dosya:
        kurallar = {kural["madde"]: kural for kural in yaml.safe_load(dosya)["kurallar"]}

    sonuclar = [
        madde_1(None, _BUGUN),
        madde_2(None),
        madde_3(None, None),
        madde_4(None, None),
        madde_11(None),
        madde_13(None),
        madde_14(None),
        madde_15(None),
        sonuc(0, Karar.BELIRSIZ, "Örnek gerekçe.", {}),
    ]
    for kural_sonucu in sonuclar:
        kural = kurallar[kural_sonucu.madde]
        assert kural_sonucu.baslik == kural["baslik"]
        assert kural_sonucu.karar_turu.value == kural["karar_turu"]
