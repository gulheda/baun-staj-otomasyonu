import pytest
from pydantic import ValidationError

from staj_denetim.sonuc import BelgeDenetimSonucu, Karar, KuralSonucu


@pytest.mark.parametrize("gerekce", ["", " \t\n"])
def test_bos_gerekce_reddedilir(kural_sonucu: KuralSonucu, gerekce: str) -> None:
    with pytest.raises(ValidationError, match="gerekce"):
        KuralSonucu.model_validate(kural_sonucu.model_dump() | {"gerekce": gerekce})


@pytest.mark.parametrize("madde", [-1, 27])
def test_aralik_disindaki_madde_reddedilir(kural_sonucu: KuralSonucu, madde: int) -> None:
    with pytest.raises(ValidationError, match="madde"):
        KuralSonucu.model_validate(kural_sonucu.model_dump() | {"madde": madde})


@pytest.mark.parametrize("madde", [0, 26])
def test_sinir_maddeleri_kabul_edilir(kural_sonucu: KuralSonucu, madde: int) -> None:
    sonuc = KuralSonucu.model_validate(kural_sonucu.model_dump() | {"madde": madde})
    assert sonuc.madde == madde


def test_kanit_sozlugu_her_sonuc_icin_ayridir(kural_sonucu: KuralSonucu) -> None:
    diger = KuralSonucu.model_validate(kural_sonucu.model_dump(exclude={"kanit"}))

    kural_sonucu.kanit["alan"] = "örnek"

    assert diger.kanit == {}


def test_ozet_kararlari_sayar_ve_sifirlari_icerir(kural_sonucu: KuralSonucu) -> None:
    belge = BelgeDenetimSonucu(
        belge_kimligi="sentetik-belge",
        sonuclar=[
            kural_sonucu,
            kural_sonucu.model_copy(update={"madde": 1}),
            kural_sonucu.model_copy(update={"madde": 2}),
            kural_sonucu.model_copy(update={"madde": 4, "karar": Karar.YANLIS}),
        ],
    )

    assert belge.ozet() == {"DOGRU": 3, "YANLIS": 1, "BELIRSIZ": 0, "KAPSAM_DISI": 0}


def test_madde_numarasiyla_sonuc_bulunur(kural_sonucu: KuralSonucu) -> None:
    belge = BelgeDenetimSonucu(belge_kimligi="sentetik-belge", sonuclar=[kural_sonucu])

    assert belge.madde(3) == kural_sonucu
    with pytest.raises(KeyError) as hata:
        belge.madde(1)
    assert hata.value.args == (1,)
