from importlib.resources import files
from typing import Any

import yaml

from staj_denetim.sonuc import Karar, KararTuru, KuralSonucu


def _kural_bilgilerini_yukle() -> dict[int, tuple[str, KararTuru]]:
    kaynak = files("staj_denetim").joinpath("veri", "ek1_kurallar.yaml")
    with kaynak.open(encoding="utf-8") as dosya:
        kurallar = yaml.safe_load(dosya)["kurallar"]
    return {kural["madde"]: (kural["baslik"], KararTuru(kural["karar_turu"])) for kural in kurallar}


_KURAL_BILGILERI = _kural_bilgilerini_yukle()


def sonuc(madde: int, karar: Karar, gerekce: str, kanit: dict[str, Any]) -> KuralSonucu:
    baslik, karar_turu = _KURAL_BILGILERI[madde]
    return KuralSonucu(
        madde=madde, baslik=baslik, karar=karar, karar_turu=karar_turu, gerekce=gerekce, kanit=kanit
    )
