from collections.abc import Callable
from itertools import product

import pytest

from staj_denetim.imza_kase import KutuOkumasi
from staj_denetim.kurallar.imza_kase_maddeleri import madde_19, madde_20, madde_22
from staj_denetim.sonuc import Karar, KararTuru, KuralSonucu

_DEGERLER = (True, False, None)
type Madde = Callable[[KutuOkumasi, bool | None, bool], KuralSonucu]


@pytest.mark.parametrize(("no", "madde"), [(19, madde_19), (20, madde_20), (22, madde_22)])
@pytest.mark.parametrize(("var", "islak", "yapistirilmamis"), list(product(_DEGERLER, repeat=3)))
def test_uc_kosulun_birlesimi(
    no: int, madde: Madde, var: bool | None, islak: bool | None, yapistirilmamis: bool | None
) -> None:
    gorunum = None if yapistirilmamis is None else not yapistirilmamis
    okuma = KutuOkumasi(
        var=var, islak=islak, yapistirilmis_gorunum=gorunum, gerekce="Sentetik gözlem."
    )
    sonuc = madde(okuma, False, False)
    assert sonuc.madde == no
    assert sonuc.karar_turu == KararTuru.MODEL_PDF
    if var is False or islak is False or yapistirilmamis is False:
        assert sonuc.karar == Karar.YANLIS
    elif var and islak and yapistirilmamis:
        assert sonuc.karar == Karar.DOGRU
    else:
        assert sonuc.karar == Karar.BELIRSIZ
    assert sonuc.kanit["var"] == {"deger": var, "kaynak": "model"}
    assert sonuc.kanit["islak"] == {"deger": islak, "kaynak": "model"}
    assert sonuc.kanit["yapistirilmamis"]["deger"] is yapistirilmamis
    assert okuma.gerekce in sonuc.gerekce
    assert "PDF" in sonuc.gerekce and "tekrar" in sonuc.gerekce and "model" in sonuc.gerekce


@pytest.mark.parametrize(
    ("pdf", "tekrar", "gorunum"), list(product(_DEGERLER, (True, False), _DEGERLER))
)
def test_yapistirma_kaynaklarinin_birlesimi(
    pdf: bool | None, tekrar: bool, gorunum: bool | None
) -> None:
    okuma = KutuOkumasi(
        var=True, islak=True, yapistirilmis_gorunum=gorunum, gerekce="Mürekkep izi var."
    )
    sonuc = madde_20(okuma, pdf, tekrar)
    if pdf or tekrar or gorunum:
        assert sonuc.karar == Karar.YANLIS
    elif pdf is False and gorunum is False:
        assert sonuc.karar == Karar.DOGRU
    else:
        assert sonuc.karar == Karar.BELIRSIZ
    if pdf is None:
        assert "konum belirlenemedi" in sonuc.gerekce
    assert sonuc.kanit["yapistirilmamis"]["kaynaklar"] == {
        "pdf_yapistirma": pdf,
        "tekrar_var": tekrar,
        "yapistirilmis_gorunum": gorunum,
    }


def test_ornek_14_yesil_zeminli_imza_fotografi() -> None:
    okuma = KutuOkumasi(
        var=True, islak=None, yapistirilmis_gorunum=True, gerekce="Düz yeşil zeminli imza."
    )
    sonuc = madde_22(okuma, pdf_yapistirma=None, tekrar_var=False)
    assert sonuc.karar == Karar.YANLIS
    assert "yeşil zemin" in sonuc.gerekce


def test_ornek_04_15_ayni_kase() -> None:
    okuma = KutuOkumasi(
        var=True, islak=True, yapistirilmis_gorunum=False, gerekce="Kaşe mürekkepli görünüyor."
    )
    sonuc = madde_19(okuma, pdf_yapistirma=False, tekrar_var=True)
    assert sonuc.karar == Karar.YANLIS
    assert "tekrarı var" in sonuc.gerekce


def test_ornek_06_islak_isim_kasesi() -> None:
    okuma = KutuOkumasi(
        var=True, islak=True, yapistirilmis_gorunum=False, gerekce="Islak isim kaşesi."
    )
    assert madde_19(okuma, pdf_yapistirma=False, tekrar_var=False).karar == Karar.DOGRU
