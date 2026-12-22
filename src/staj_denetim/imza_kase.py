from importlib.resources import files
from logging import getLogger

from pydantic import BaseModel, ConfigDict, Field

from staj_denetim.model_istemcisi import ModelIstemcisi

_logger = getLogger(__name__)


class KutuOkumasi(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, str_strip_whitespace=True)

    var: bool | None
    islak: bool | None
    yapistirilmis_gorunum: bool | None
    gerekce: str = Field(min_length=1)


class ImzaKaseOkumasi(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    yetkili_kase: KutuOkumasi
    yetkili_imza: KutuOkumasi
    ogrenci_imza: KutuOkumasi


def imza_kase_degerlendir(istemci: ModelIstemcisi, sayfa_png: bytes) -> ImzaKaseOkumasi:
    istem = files("staj_denetim").joinpath("istemler", "imza_kase.md").read_text(encoding="utf-8")
    sema = ImzaKaseOkumasi.model_json_schema()
    for _ in range(2):
        try:
            yanit = istemci.tamamla(istem, goruntuler=[sayfa_png], json_semasi=sema)
            return ImzaKaseOkumasi.model_validate_json(yanit)
        except (ValueError, KeyError, IndexError, TypeError):
            # Modelin yanıtı veya yanıt zarfı bozuk olabilir. İçeriğini günlüğe yazma.
            continue

    hata = "İmza ve kaşe için iki denemede de geçerli model yanıtı alınamadı."
    _logger.error(hata)
    belirsiz = KutuOkumasi(var=None, islak=None, yapistirilmis_gorunum=None, gerekce=hata)
    return ImzaKaseOkumasi(yetkili_kase=belirsiz, yetkili_imza=belirsiz, ogrenci_imza=belirsiz)
