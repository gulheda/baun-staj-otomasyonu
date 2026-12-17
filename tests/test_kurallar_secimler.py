from collections.abc import Callable

import pytest

from staj_denetim.kurallar.secimler import madde_11, madde_13, madde_14
from staj_denetim.sonuc import Karar, KuralSonucu


@pytest.mark.parametrize(("kural", "madde"), [(madde_11, 11), (madde_13, 13), (madde_14, 14)])
@pytest.mark.parametrize(
    ("deger", "karar", "gerekce", "secim"),
    [
        ("H", Karar.DOGRU, "Hayır olarak", False),
        ("Hayır", Karar.DOGRU, "Hayır olarak", False),
        ("E", Karar.DOGRU, "Evet olarak", True),
        (" E ", Karar.DOGRU, "Evet olarak", True),
        ("evet", Karar.DOGRU, "Evet olarak", True),
        ("  HAYIR  ", Karar.DOGRU, "Hayır olarak", False),
        ("", Karar.YANLIS, "alan boş", None),
        ("—", Karar.YANLIS, "alan boş", None),
        ("X", Karar.YANLIS, "E, H, Evet veya Hayır", None),
        (" E/H ", Karar.YANLIS, "E, H, Evet veya Hayır", None),
    ],
)
def test_secim_maddeleri(
    kural: Callable[[str | None], KuralSonucu],
    madde: int,
    deger: str,
    karar: Karar,
    gerekce: str,
    secim: bool | None,
) -> None:
    sonuc = kural(deger)
    assert sonuc.madde == madde
    assert sonuc.karar is karar
    assert gerekce in sonuc.gerekce
    if madde == 13:
        assert sonuc.kanit == {"cumartesi_sayilir": secim}
