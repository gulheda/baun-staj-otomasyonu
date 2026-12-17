from staj_denetim.dogrulayicilar import bos_mu, eh_coz
from staj_denetim.kurallar.temel import sonuc
from staj_denetim.sonuc import Karar, KuralSonucu


def _secim_sonucu(madde: int, alan: str, deger: str | None) -> KuralSonucu:
    secim = eh_coz(deger)
    kanit = {"cumartesi_sayilir": secim} if madde == 13 else {}
    if bos_mu(deger):
        return sonuc(madde, Karar.YANLIS, f"{alan} bilgisi yazılmamış (alan boş).", kanit)
    if secim is None:
        return sonuc(madde, Karar.YANLIS, f"{alan} bilgisi E, H, Evet veya Hayır olmalıdır.", kanit)
    secim_adi = "Evet" if secim else "Hayır"
    return sonuc(madde, Karar.DOGRU, f"{alan} bilgisi {secim_adi} olarak yazılmış.", kanit)


def madde_11(deger: str | None) -> KuralSonucu:
    return _secim_sonucu(11, "Yurt dışı stajı", deger)


def madde_13(deger: str | None) -> KuralSonucu:
    return _secim_sonucu(13, "Cumartesi çalışma", deger)


def madde_14(deger: str | None) -> KuralSonucu:
    return _secim_sonucu(14, "Ücret", deger)
