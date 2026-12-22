from dataclasses import dataclass
from importlib.resources import files

from pydantic import ValidationError

from staj_denetim.alanlar import Ek1Alanlari, ek1_json_semasi
from staj_denetim.model_istemcisi import ModelIstemcisi


@dataclass(frozen=True)
class CikarimSonucu:
    alanlar: Ek1Alanlari | None
    ham_yanit: str
    hata: str | None = None
    ilk_ham_yanit: str | None = None


def alanlari_cikar(istemci: ModelIstemcisi, goruntuler: list[bytes]) -> CikarimSonucu:
    kaynak = files("staj_denetim").joinpath("istemler", "ek1_alanlar.md")
    istem, duzeltme = kaynak.read_text(encoding="utf-8").split("<!-- düzeltme -->")
    sema = ek1_json_semasi()

    def yanit_al(metin: str) -> str:
        return istemci.tamamla(metin.strip(), goruntuler=goruntuler, json_semasi=sema)

    ilk_yanit = yanit_al(istem)
    try:
        alanlar = Ek1Alanlari.model_validate_json(ilk_yanit, strict=True)
    except ValidationError:
        pass
    else:
        return CikarimSonucu(alanlar, ilk_yanit)

    yanit = yanit_al(istem + duzeltme)
    try:
        alanlar = Ek1Alanlari.model_validate_json(yanit, strict=True)
    except ValidationError as hata:
        sorun = hata.errors(include_input=False)[0]
        konum = ".".join(map(str, sorun["loc"])) or "JSON"
        mesaj = f"İkinci yanıt da doğrulanamadı ({konum}, {sorun['type']})."
        return CikarimSonucu(None, yanit, hata=mesaj, ilk_ham_yanit=ilk_yanit)
    return CikarimSonucu(alanlar, yanit, ilk_ham_yanit=ilk_yanit)
