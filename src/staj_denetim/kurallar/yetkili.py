from staj_denetim.dogrulayicilar import (
    ad_soyad_gecerli,
    bos_mu,
    dahili_mi,
    telefon_turu,
    telefonlari_ayir,
)
from staj_denetim.kurallar.firma import dolu_alan_sonucu
from staj_denetim.kurallar.kase import (
    KaseOkumasi,
    alan_sonucu,
    bos_iletisim_sonucu,
    eposta_sonucu,
    ilk_gecerli_telefon,
)
from staj_denetim.kurallar.temel import sonuc
from staj_denetim.sonuc import Karar, KuralSonucu


def madde_15(ad_soyad: str | None) -> KuralSonucu:
    gecerli, gerekce = ad_soyad_gecerli(ad_soyad, unvan_izinli=True)
    return sonuc(15, Karar.DOGRU if gecerli else Karar.YANLIS, gerekce, {})


def madde_16(unvan: str | None) -> KuralSonucu:
    return dolu_alan_sonucu(16, "Görev unvanı", unvan)


def madde_17(yetkili_epostasi: str | None, yetkili_kasesi: KaseOkumasi) -> KuralSonucu:
    return eposta_sonucu(17, yetkili_epostasi, "yetkili", yetkili_kasesi)


def madde_18(
    yetkili_telefonu: str | None,
    yetkili_kasesi: KaseOkumasi,
    firma_telefonu: str | None,
    firma_kasesi: KaseOkumasi,
) -> KuralSonucu:
    if bos_mu(yetkili_telefonu):
        return bos_iletisim_sonucu(18, yetkili_telefonu, "yetkili", "telefon", yetkili_kasesi)
    if telefon_turu(yetkili_telefonu) != "gecersiz":
        return alan_sonucu(18, yetkili_telefonu, Karar.DOGRU, "Numara telefon biçimine uyuyor.")
    if not dahili_mi(yetkili_telefonu):
        gerekce = "Cep, sabit, 850, 444 veya 2 ila 6 haneli bir dahili numara gerekir."
        return alan_sonucu(18, yetkili_telefonu, Karar.YANLIS, gerekce)

    firma_numarasi = ilk_gecerli_telefon(telefonlari_ayir(firma_telefonu))
    if firma_numarasi is not None:
        gerekce = (
            f"Firma telefon alanında geçerli numara var ({firma_numarasi}), dahili kabul edildi."
        )
        return alan_sonucu(18, yetkili_telefonu, Karar.DOGRU, gerekce)

    kase_numarasi = ilk_gecerli_telefon(firma_kasesi.telefonlar) if firma_kasesi.var else None
    if kase_numarasi is not None:
        gerekce = f"Firma kaşesinde geçerli numara var ({kase_numarasi}), dahili kabul edildi."
        return alan_sonucu(18, yetkili_telefonu, Karar.DOGRU, gerekce)

    gerekce = (
        "Dahili numara için firma telefon alanında veya firma kaşesinde geçerli numara gerekir."
    )
    return alan_sonucu(18, yetkili_telefonu, Karar.YANLIS, gerekce)
