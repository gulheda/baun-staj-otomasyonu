from collections.abc import Iterable
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field

from staj_denetim.dogrulayicilar import bos_mu, eposta_gecerli, telefon_turu, yabanci_telefon_mu
from staj_denetim.kurallar.temel import sonuc
from staj_denetim.sonuc import Karar, KuralSonucu


class KaseOkumasi(BaseModel):
    model_config = ConfigDict(frozen=True)

    var: bool | None  # Henüz imzalanmamış web formunda bilinmiyor.
    metin: str | None
    telefonlar: list[str] = Field(default_factory=list)
    epostalar: list[str] = Field(default_factory=list)

    @classmethod
    def yok(cls) -> Self:
        return cls(var=False, metin=None)


def telefon_gecerli(telefon: str, yabanci: bool = False) -> bool:
    """Yurt dışı stajında yabancı numara da geçerlidir (W-41 Y2)."""
    return telefon_turu(telefon) != "gecersiz" or (yabanci and yabanci_telefon_mu(telefon))


def ilk_gecerli_telefon(telefonlar: Iterable[str], yabanci: bool = False) -> str | None:
    return next((telefon for telefon in telefonlar if telefon_gecerli(telefon, yabanci)), None)


def alan_sonucu(
    madde: int,
    deger: str | None,
    karar: Karar,
    gerekce: str,
    *,
    kase_degeri: str | None = None,
) -> KuralSonucu:
    istisna = kase_degeri is not None
    kanit = {"deger": deger, "kase_istisnasi": istisna}
    if istisna:
        kanit["kase_degeri"] = kase_degeri
    istisna_gerekcesi = "Kaşe istisnası uygulandı." if istisna else "Kaşe istisnası uygulanmadı."
    deger_gerekcesi = "" if deger is None else f"Alan değeri {deger!r}. "
    return sonuc(madde, karar, f"{deger_gerekcesi}{gerekce} {istisna_gerekcesi}", kanit)


def bos_iletisim_sonucu(
    madde: int,
    deger: str | None,
    bolum: str,
    bilgi: Literal["telefon", "e-posta"],
    kase: KaseOkumasi,
) -> KuralSonucu:
    if kase.var is None:
        return alan_sonucu(
            madde, deger, Karar.YANLIS, f"Alan boş. Forma geçerli bir {bilgi} yazın."
        )
    if not kase.var:
        return alan_sonucu(madde, deger, Karar.YANLIS, f"Alan boş, {bolum} kaşesi yok.")

    if bilgi == "telefon":
        gecerli = ilk_gecerli_telefon(kase.telefonlar)
    else:
        gecerli = next((eposta for eposta in kase.epostalar if eposta_gecerli(eposta)), None)

    if gecerli is None:
        gerekce = f"Alan boş, {bolum} kaşesinde geçerli {bilgi} bulunamadı."
        return alan_sonucu(madde, deger, Karar.YANLIS, gerekce)

    gerekce = f"Alan boş, {bolum} kaşesinde geçerli {bilgi} var ({gecerli})."
    return alan_sonucu(madde, deger, Karar.DOGRU, gerekce, kase_degeri=gecerli)


def eposta_sonucu(madde: int, deger: str | None, bolum: str, kase: KaseOkumasi) -> KuralSonucu:
    if bos_mu(deger):
        return bos_iletisim_sonucu(madde, deger, bolum, "e-posta", kase)
    if eposta_gecerli(deger):
        return alan_sonucu(madde, deger, Karar.DOGRU, "Adres e-posta biçimine uyuyor.")
    gerekce = (
        "E-posta adresi boşluksuz olmalı ve tek @ içermeli. "
        "@ öncesine kullanıcı adı, sonrasına noktalı alan adı yazılmalı."
    )
    return alan_sonucu(madde, deger, Karar.YANLIS, gerekce)
