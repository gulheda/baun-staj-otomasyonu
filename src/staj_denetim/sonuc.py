from enum import StrEnum
from typing import Annotated, Any

from pydantic import BaseModel, Field, StringConstraints


class Karar(StrEnum):
    DOGRU = "DOGRU"
    YANLIS = "YANLIS"
    BELIRSIZ = "BELIRSIZ"
    KAPSAM_DISI = "KAPSAM_DISI"


class KararTuru(StrEnum):
    KURAL = "KURAL"
    MODEL = "MODEL"
    MODEL_PDF = "MODEL_PDF"


class KuralSonucu(BaseModel):
    madde: int = Field(ge=0, le=26)
    baslik: str
    karar: Karar
    karar_turu: KararTuru
    gerekce: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    kanit: dict[str, Any] = Field(default_factory=dict)


class DenetimIzi(BaseModel):
    model_adi: str | None = None
    sure_saniye: float = 0.0
    ham_yanitlar: dict[str, str] = Field(default_factory=dict)
    hata: str | None = None


class BelgeDenetimSonucu(BaseModel):
    belge_kimligi: str
    sonuclar: list[KuralSonucu]
    iz: DenetimIzi = Field(default_factory=DenetimIzi)

    def ozet(self) -> dict[str, int]:
        sayimlar = {karar.value: 0 for karar in Karar}
        for sonuc in self.sonuclar:
            sayimlar[sonuc.karar.value] += 1
        return sayimlar

    def madde(self, n: int) -> KuralSonucu:
        for sonuc in self.sonuclar:
            if sonuc.madde == n:
                return sonuc
        raise KeyError(n)
