import pytest
from pydantic import ValidationError

from staj_denetim.kurallar.firma import madde_5, madde_6, madde_7, madde_8
from staj_denetim.kurallar.kase import KaseOkumasi
from staj_denetim.sonuc import Karar, KararTuru

KASE_YOK = KaseOkumasi.yok()
KASE_BOS = KaseOkumasi(var=True, metin="Örnek Yazılım A.Ş.")
TELEFON_KASESI = KaseOkumasi(var=True, metin=None, telefonlar=["612 1400", "0216 234 34 10"])
EPOSTA_KASESI = KaseOkumasi(var=True, metin=None, epostalar=["info@ornek", "info@ornek.com"])


def test_kase_okumasi_yok() -> None:
    assert KASE_YOK.model_dump() == {"var": False, "metin": None, "telefonlar": [], "epostalar": []}
    with pytest.raises(ValidationError, match="frozen_instance"):
        KASE_YOK.var = True


@pytest.mark.parametrize(
    ("n", "deger", "karar", "baslik"),
    [
        (5, "Örnek Yazılım A.Ş.", Karar.DOGRU, "Firma adı girilmiş mi?"),
        (5, "Örnek Firma", Karar.DOGRU, "Firma adı girilmiş mi?"),
        (5, "  Örnek Atölye  ", Karar.DOGRU, "Firma adı girilmiş mi?"),
        (5, "", Karar.YANLIS, "Firma adı girilmiş mi?"),
        (5, "—", Karar.YANLIS, "Firma adı girilmiş mi?"),
        (5, " YOK ", Karar.YANLIS, "Firma adı girilmiş mi?"),
        (6, "Yazılım", Karar.DOGRU, "Faaliyet alanı girilmiş mi?"),
        (6, "Perakende", Karar.DOGRU, "Faaliyet alanı girilmiş mi?"),
        (6, "  Lojistik  ", Karar.DOGRU, "Faaliyet alanı girilmiş mi?"),
        (6, None, Karar.YANLIS, "Faaliyet alanı girilmiş mi?"),
        (6, " \t ", Karar.YANLIS, "Faaliyet alanı girilmiş mi?"),
        (6, "-", Karar.YANLIS, "Faaliyet alanı girilmiş mi?"),
    ],
)
def test_zorunlu_firma_alani(n: int, deger: str | None, karar: Karar, baslik: str) -> None:
    sonuc = {5: madde_5, 6: madde_6}[n](deger)
    assert sonuc.madde == n
    assert sonuc.baslik == baslik
    assert sonuc.karar_turu is KararTuru.KURAL
    assert sonuc.karar is karar
    assert sonuc.kanit == {"deger": deger, "kase_istisnasi": False}
    assert "Kaşe istisnası uygulanmadı." in sonuc.gerekce


@pytest.mark.parametrize(
    ("telefon", "kase", "karar", "istisna"),
    [
        ("0216 234 34 10", KASE_YOK, Karar.DOGRU, False),
        ("612 1400", KASE_YOK, Karar.YANLIS, False),
        ("612 1400 / 0850 222 07 24", KASE_YOK, Karar.DOGRU, False),
        ("444 1 234", KASE_YOK, Karar.DOGRU, False),
        ("", TELEFON_KASESI, Karar.DOGRU, True),
        ("", KASE_BOS, Karar.YANLIS, False),
        ("", KASE_YOK, Karar.YANLIS, False),
        ("612 1400 ve dah. 10116", TELEFON_KASESI, Karar.YANLIS, False),
        ("; /", TELEFON_KASESI, Karar.YANLIS, False),
        ("—", KaseOkumasi(var=True, metin=None, telefonlar=["10116"]), Karar.YANLIS, False),
        (None, TELEFON_KASESI.model_copy(update={"var": False}), Karar.YANLIS, False),
    ],
)
def test_madde_7(telefon: str | None, kase: KaseOkumasi, karar: Karar, istisna: bool) -> None:
    sonuc = madde_7(telefon, kase)
    assert sonuc.madde == 7
    assert sonuc.karar is karar
    assert sonuc.kanit["deger"] == telefon
    assert sonuc.kanit["kase_istisnasi"] is istisna
    if istisna:
        assert sonuc.kanit["kase_degeri"] == "0216 234 34 10"
        assert "0216 234 34 10" in sonuc.gerekce
        assert "Kaşe istisnası uygulandı." in sonuc.gerekce
    else:
        assert "Kaşe istisnası uygulanmadı." in sonuc.gerekce


@pytest.mark.parametrize(
    ("eposta", "kase", "karar", "istisna"),
    [
        ("info@ornek.com.tr", KASE_YOK, Karar.DOGRU, False),
        ("info@ornek", KASE_YOK, Karar.YANLIS, False),
        ("", EPOSTA_KASESI, Karar.DOGRU, True),
        ("", KASE_YOK, Karar.YANLIS, False),
        ("a+b@example.invalid", KASE_BOS, Karar.DOGRU, False),
        ("info@ornek", EPOSTA_KASESI, Karar.YANLIS, False),
        ("-", KaseOkumasi(var=True, metin=None, epostalar=["info@ornek"]), Karar.YANLIS, False),
        (None, EPOSTA_KASESI.model_copy(update={"var": False}), Karar.YANLIS, False),
    ],
)
def test_madde_8(eposta: str | None, kase: KaseOkumasi, karar: Karar, istisna: bool) -> None:
    sonuc = madde_8(eposta, kase)
    assert sonuc.madde == 8
    assert sonuc.karar is karar
    assert sonuc.kanit["deger"] == eposta
    assert sonuc.kanit["kase_istisnasi"] is istisna
    if istisna:
        assert sonuc.kanit["kase_degeri"] == "info@ornek.com"
        assert "firma kaşesinde geçerli e-posta var (info@ornek.com)" in sonuc.gerekce


@pytest.mark.parametrize("numara", ["+49 30 1234567", "+44 20 7946 0958", "0031 20 123 4567"])
def test_madde_7_yurt_disi_stajinda_yabanci_numara_kabul(numara: str) -> None:
    """W-41 Y2 (K-39): yurt dışı stajında ülke kodlu numara geçerli; yurt içinde değil."""
    assert madde_7(numara, KASE_YOK, "E").karar == Karar.DOGRU
    assert madde_7(numara, KASE_YOK, "H").karar == Karar.YANLIS
    assert madde_7(numara, KASE_YOK).karar == Karar.YANLIS
