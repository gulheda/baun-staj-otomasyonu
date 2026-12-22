from importlib.resources import files

import pytest
from pydantic import ValidationError

from staj_denetim.alanlar import BaslikKutusu, Ek1Alanlari, ek1_json_semasi
from staj_denetim.kurallar.kase import KaseOkumasi


def test_sema_ve_istem_butun_alanlari_icerir() -> None:
    sema = ek1_json_semasi()
    assert sema == Ek1Alanlari.model_json_schema()
    metin_alanlari = {
        "sag_ust_ibare",
        "baslik_metni",
        "ogrenci_no",
        "ad_soyad",
        "tc_kimlik",
        "uyruk",
        "eposta",
        "telefon",
        "firma_adi",
        "faaliyet_alani",
        "firma_telefonu",
        "firma_epostasi",
        "calisan_sayisi",
        "muhendis_sayisi_alani",
        "yurt_disi",
        "baslangic",
        "bitis",
        "cumartesi",
        "ucret",
        "gun_sayisi_alani",
        "yetkili_ad_soyad",
        "yetkili_unvan",
        "yetkili_eposta",
        "yetkili_telefon",
        "onay_tarihi",
    }
    assert set(sema["required"]) == metin_alanlari | {
        "firma_kasesi",
        "yetkili_kasesi",
        "baslik_kutusu",
        "calisan_sayisi_deger",
        "muhendis_sayisi_deger",
        "muhendis_alanlari",
    }
    for ad in metin_alanlari:
        assert Ek1Alanlari.model_fields[ad].annotation == str | None
    for ad in ("firma_kasesi", "yetkili_kasesi"):
        assert Ek1Alanlari.model_fields[ad].annotation is KaseOkumasi
    assert Ek1Alanlari.model_fields["baslik_kutusu"].annotation is BaslikKutusu

    kaynak = files("staj_denetim").joinpath("istemler", "ek1_alanlar.md")
    istem = kaynak.read_text(encoding="utf-8")
    assert "# Girdi" in istem and "# Çıktı" in istem
    for model in (Ek1Alanlari, BaslikKutusu, KaseOkumasi):
        for ad in model.model_fields:
            assert f"`{ad}`" in istem


def test_baslik_kutusu_bos_ve_okunamayan_degerleri_ayirir() -> None:
    kutu = BaslikKutusu(
        dokuman_no=None, ilk_yayin_tarihi="", revizyon_tarihi="", revizyon_no="00", sayfa_no="1/1"
    )
    assert kutu.dokuman_no is None
    assert kutu.revizyon_tarihi == ""
    assert kutu.revizyon_no == "00"


@pytest.mark.parametrize(
    ("ad", "deger"),
    [
        ("revizyon_no", 0),
        ("calisan_sayisi_deger", "50"),
        ("muhendis_sayisi_deger", True),
        ("muhendis_alanlari", "Yazılım"),
        ("muhendis_alanlari", [None]),
        ("karar", "DOGRU"),
    ],
)
def test_sema_gecersiz_alanlari_reddeder(ad: str, deger: object) -> None:
    model = BaslikKutusu if ad == "revizyon_no" else Ek1Alanlari
    with pytest.raises(ValidationError) as hata:
        model.model_validate({ad: deger})
    assert any(sorun["loc"][0] == ad for sorun in hata.value.errors())
