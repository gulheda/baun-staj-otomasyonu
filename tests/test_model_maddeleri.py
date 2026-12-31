from importlib.resources import files

import pytest
import yaml

from staj_denetim.alanlar import BaslikKutusu
from staj_denetim.kurallar.model_maddeleri import (
    EK1A_BASLIK_KUTUSU,
    madde_0,
    madde_9,
    madde_10,
    madde_25,
)
from staj_denetim.sonuc import Karar, KararTuru

YAZ = "ZORUNLU STAJ KABUL FORMU (Yaz stajı)"
DONEM = "ZORUNLU STAJ KABUL FORMU (Dönem İçi)"


@pytest.mark.parametrize(
    ("ibare", "baslik", "beklenen"),
    [
        ("EK-1", YAZ, Karar.DOGRU),
        ("EK 1", YAZ, Karar.DOGRU),
        ("ek-1", YAZ, Karar.DOGRU),
        ("  EK  –  1  ", YAZ, Karar.DOGRU),
        ("EK-1A", DONEM, Karar.KAPSAM_DISI),
        ("EK-1", DONEM, Karar.YANLIS),
        ("EK 1", DONEM, Karar.YANLIS),
        ("EK-1A", YAZ, Karar.YANLIS),
        ("ek-1", "zorunlu STAJ kabul\nformu (YAZ STAJI)", Karar.DOGRU),
        ("ek-1a", "Zorunlu Staj Kabul Formu (DONEM ICI)", Karar.KAPSAM_DISI),
        ("", "EK-1A", Karar.KAPSAM_DISI),
        ("DÖNEM İÇİ", "", Karar.KAPSAM_DISI),
        ("EK-1-B", YAZ, Karar.YANLIS),
        ("EK-1B", YAZ, Karar.YANLIS),
        ("EK-10", YAZ, Karar.YANLIS),
        ("EK-1", "Yaz stajı", Karar.YANLIS),
        ("", YAZ, Karar.YANLIS),
        ("EK-1", None, Karar.BELIRSIZ),
        (None, YAZ, Karar.BELIRSIZ),
    ],
)
def test_belge_turu(ibare: str | None, baslik: str | None, beklenen: Karar) -> None:
    sonuc = madde_0(ibare, baslik)
    assert sonuc.karar == beklenen
    if (ibare, baslik) in (("EK-1", DONEM), ("EK-1A", YAZ)):
        assert "çeliş" in sonuc.gerekce


@pytest.mark.parametrize(
    ("ham", "sayi", "beklenen"),
    [
        ("50", 50, Karar.DOGRU),
        ("elli", 50, Karar.DOGRU),
        ("çok", None, Karar.YANLIS),
        ("0", 0, Karar.YANLIS),
        ("-1", -1, Karar.YANLIS),
        ("", 50, Karar.YANLIS),
        ("yok", 50, Karar.YANLIS),
        (None, None, Karar.BELIRSIZ),
    ],
)
def test_calisan_sayisi(ham: str | None, sayi: int | None, beklenen: Karar) -> None:
    assert madde_9(ham, sayi).karar == beklenen


@pytest.mark.parametrize(
    ("ham", "sayi", "alanlar", "beklenen", "gerekce"),
    [
        ("2 (Bilgisayar Mühendisi)", 2, ["Bilgisayar"], Karar.DOGRU, "Bilgisayar"),
        ("10 Elektronik, 20 Makine", 30, ["Elektronik", "Makine"], Karar.BELIRSIZ, "Elektronik"),
        ("1 Yazılım, 4 Makine", 5, ["Yazılım", "Makine"], Karar.DOGRU, "Yazılım"),
        ("18", 18, [], Karar.YANLIS, "belirtilmemiş"),
        ("5 Makine", 5, ["Makine"], Karar.BELIRSIZ, "komisyon bakar"),
        ("3 Bilg. Müh.", 3, ["Bilg. Müh."], Karar.DOGRU, "Bilg. Müh."),
        ("1 Makine, 2 Yazılım", 3, ["Makine", "Yazılım"], Karar.DOGRU, "Yazılım"),
        ("1 Bilgisayarlı Üretim", 1, ["Bilgisayarlı Üretim"], Karar.BELIRSIZ, "Bilgisayarlı"),
        ("0 Yazılım", 0, ["Yazılım"], Karar.YANLIS, "sıfırdan büyük"),
        ("Yazılım", None, ["Yazılım"], Karar.YANLIS, "sıfırdan büyük"),
        ("18", 18, ["", "—"], Karar.YANLIS, "belirtilmemiş"),
        ("", 2, ["Bilgisayar"], Karar.YANLIS, "boş"),
        (None, None, [], Karar.BELIRSIZ, "okunamadı"),
    ],
)
def test_muhendis_sayisi_ve_alanlari(
    ham: str | None, sayi: int | None, alanlar: list[str], beklenen: Karar, gerekce: str
) -> None:
    sonuc = madde_10(ham, sayi, alanlar)
    assert sonuc.karar == beklenen
    assert gerekce in sonuc.gerekce


@pytest.mark.parametrize(
    "alan",
    [
        "Bilgisayar Mühendisi",
        "Yazılım Mühendisi",
        "Yaz. Müh.",
        "BİLGİSAYAR MÜHENDİSLİĞİ",
        "BILGISAYAR",
        "YAZILIM",
        "yazilim muhendisi",
        "BİLG.  MÜH.",
    ],
)
def test_alan_es_anlamlilari_ve_turkce_yazim(alan: str) -> None:
    sonuc = madde_10(f"2 {alan}", 2, [alan])
    assert sonuc.karar == Karar.DOGRU
    assert alan in sonuc.gerekce


def kutu(revizyon_no: str, revizyon_tarihi: str | None) -> BaslikKutusu:
    return BaslikKutusu(
        dokuman_no="KDYS.FR.0296",
        ilk_yayin_tarihi="19.03.2025",
        revizyon_tarihi=revizyon_tarihi,
        revizyon_no=revizyon_no,
        sayfa_no="1/1",
    )


@pytest.mark.parametrize("tarih", ["", " ", "-", "—", "yok"])
def test_ilk_surumde_bos_revizyon_tarihi(tarih: str) -> None:
    sonuc = madde_25(kutu("00", tarih))
    assert sonuc.karar == Karar.DOGRU
    assert "İlk sürüm" in sonuc.gerekce


def test_guncel_surum() -> None:
    sonuc = madde_25(kutu("01", "08.07.2026"))
    assert sonuc.karar == Karar.DOGRU
    assert "Güncel sürüm" in sonuc.gerekce


@pytest.mark.parametrize(
    ("no", "tarih"),
    [("00", "14/07/2026"), ("01", ""), ("00", "08.07.2026"), ("01", "08/07/2026")],
)
def test_karisik_ve_degistirilmis_surumler(no: str, tarih: str) -> None:
    sonuc = madde_25(kutu(no, tarih))
    assert sonuc.karar == Karar.YANLIS
    ilk, guncel = sonuc.gerekce.split("Güncel sürüm")
    assert "İlk sürüm" in ilk
    assert ("Revizyon No" if no == "01" else "Revizyon Tarihi") in ilk
    assert ("Revizyon No" if no == "00" else "Revizyon Tarihi") in guncel


@pytest.mark.parametrize(
    ("alan", "deger", "ad"),
    [
        ("dokuman_no", "KDYS.FR.0297", "Doküman No"),
        ("ilk_yayin_tarihi", "19/03/2025", "İlk Yayın Tarihi"),
        ("revizyon_no", "0", "Revizyon No"),
        ("sayfa_no", "1/2", "Sayfa No"),
    ],
)
def test_baslik_kutusunda_tam_eslesme_gerekir(alan: str, deger: str, ad: str) -> None:
    sonuc = madde_25(kutu("00", "").model_copy(update={alan: deger}))
    assert sonuc.karar == Karar.YANLIS
    assert ad in sonuc.gerekce


def test_okunamayan_revizyon_tarihi_bos_sayilmaz() -> None:
    sonuc = madde_25(kutu("00", None))
    assert sonuc.karar == Karar.BELIRSIZ
    assert "Revizyon Tarihi" in sonuc.gerekce


def test_dokuman_no_okunamasa_da_karisik_surum_yanlis() -> None:
    sonuc = madde_25(kutu("01", "").model_copy(update={"dokuman_no": None}))
    assert sonuc.karar == Karar.YANLIS
    ilk, guncel = sonuc.gerekce.split("Güncel sürüm")
    assert "Revizyon No" in ilk
    assert "Revizyon Tarihi" in guncel


def test_dokuman_no_okunamiyorsa_guncel_surum_belirsiz() -> None:
    sonuc = madde_25(kutu("01", "08.07.2026").model_copy(update={"dokuman_no": None}))
    assert sonuc.karar == Karar.BELIRSIZ
    assert "Doküman No" in sonuc.gerekce


def test_model_maddeleri_yaml_bilgilerini_ve_kaniti_tasir() -> None:
    kaynak = files("staj_denetim").joinpath("veri", "ek1_kurallar.yaml")
    kurallar = yaml.safe_load(kaynak.read_text(encoding="utf-8"))["kurallar"]
    basliklar = {kural["madde"]: kural["baslik"] for kural in kurallar}
    sonuclar = [
        madde_0("EK-1", YAZ),
        madde_9("elli", 50),
        madde_10("2 Yazılım", 2, ["Yazılım"]),
        madde_25(kutu("00", "")),
    ]
    for madde, sonuc in zip((0, 9, 10, 25), sonuclar, strict=True):
        assert sonuc.madde == madde
        assert sonuc.baslik == basliklar[madde]
        assert sonuc.karar_turu == KararTuru.MODEL
        assert sonuc.kanit


# ── W-21: dönem stajı (EK-1A) ──


@pytest.mark.parametrize(
    ("ibare", "baslik", "beklenen"),
    [
        ("EK-1A", DONEM, Karar.DOGRU),
        ("EK 1A", "ZORUNLU STAJ KABUL  FORMU (Dönem içi)", Karar.DOGRU),
        ("", "DÖNEM İÇİ ZORUNLU STAJ KABUL FORMU", Karar.DOGRU),  # fakültenin kendi formu
        ("EK-1", YAZ, Karar.YANLIS),  # tür uyuşmazlığı: dönem başvurusunda yaz formu
        ("EK-1", DONEM, Karar.YANLIS),
        ("EK-1A", YAZ, Karar.YANLIS),
        ("EK-1A", "ZORUNLU STAJ KABUL FORMU", Karar.YANLIS),
        (None, DONEM, Karar.BELIRSIZ),
    ],
)
def test_donem_stajinda_ek1a_beklenir(ibare: str | None, baslik: str, beklenen: Karar) -> None:
    assert madde_0(ibare, baslik, donem_staji=True).karar is beklenen


def test_yaz_stajinda_ek1a_kapsam_disi_kalir() -> None:
    assert madde_0("EK-1A", DONEM).karar is Karar.KAPSAM_DISI
    assert madde_0("EK-1", YAZ).karar is Karar.DOGRU


def test_donem_stajinda_ek1a_baslik_kutusu() -> None:
    ek1a = EK1A_BASLIK_KUTUSU
    assert madde_25(ek1a, donem_staji=True).karar is Karar.DOGRU
    assert madde_25(ek1a).karar is Karar.YANLIS
    yaz = kutu("01", "08.07.2026")
    assert madde_25(yaz).karar is Karar.DOGRU
    assert madde_25(yaz, donem_staji=True).karar is Karar.YANLIS


@pytest.mark.parametrize("no", ["KDYS.FR.0398", "KDYS.FR.0297"])
def test_donem_baslik_kutusunda_iki_form_numarasi(no: str) -> None:
    kutu_1a = EK1A_BASLIK_KUTUSU.model_copy(update={"dokuman_no": no})
    assert madde_25(kutu_1a, donem_staji=True).karar == Karar.DOGRU


def test_baska_dal_secenegi_kabul_edilir() -> None:
    """K-39: formdaki "Bu alanda çalışan başka dal" seçeneği madde 10'u geçirir."""
    sonuc = madde_10("2 (Bu alanda çalışan başka dal)", 2, ["Bu alanda çalışan başka dal"])
    assert sonuc.karar == Karar.DOGRU
