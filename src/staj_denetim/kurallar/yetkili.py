from staj_denetim.dogrulayicilar import ad_soyad_gecerli
from staj_denetim.kurallar.temel import sonuc
from staj_denetim.sonuc import Karar, KuralSonucu


def madde_15(ad_soyad: str | None) -> KuralSonucu:
    gecerli, gerekce = ad_soyad_gecerli(ad_soyad, unvan_izinli=True)
    return sonuc(15, Karar.DOGRU if gecerli else Karar.YANLIS, gerekce, {})
