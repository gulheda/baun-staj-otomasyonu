from staj_denetim.dogrulayicilar import (
    ad_soyad_gecerli,
    bos_mu,
    dahili_mi,
    eh_coz,
    telefonlari_ayir,
)
from staj_denetim.kurallar.firma import dolu_alan_sonucu
from staj_denetim.kurallar.kase import (
    KaseOkumasi,
    alan_sonucu,
    bos_iletisim_sonucu,
    eposta_sonucu,
    ilk_gecerli_telefon,
    telefon_gecerli,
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
    yurt_disi: str | None = None,
) -> KuralSonucu:
    yabanci = eh_coz(yurt_disi) is True
    if bos_mu(yetkili_telefonu):
        return bos_iletisim_sonucu(18, yetkili_telefonu, "yetkili", "telefon", yetkili_kasesi)

    numaralar = telefonlari_ayir(yetkili_telefonu)
    if not numaralar:
        gerekce = "Yetkili telefon alanında numara bulunamadı."
        return alan_sonucu(18, yetkili_telefonu, Karar.YANLIS, gerekce)

    bicime_uymayanlar = [numara for numara in numaralar if not telefon_gecerli(numara, yabanci)]
    if not bicime_uymayanlar:
        gerekce = "Yazılan her numara telefon biçimine uyuyor."
        return alan_sonucu(18, yetkili_telefonu, Karar.DOGRU, gerekce)

    for numara in bicime_uymayanlar:
        if not dahili_mi(numara):
            gerekce = (
                f"{numara!r} geçersiz. "
                "Cep, sabit, 850, 444 veya 2 ila 6 haneli bir dahili numara gerekir."
            )
            return alan_sonucu(18, yetkili_telefonu, Karar.YANLIS, gerekce)

    firma_numarasi = ilk_gecerli_telefon(telefonlari_ayir(firma_telefonu), yabanci)
    if firma_numarasi is not None:
        gerekce = (
            f"Firma telefon alanında geçerli numara var ({firma_numarasi}), dahili kabul edildi."
        )
        return alan_sonucu(18, yetkili_telefonu, Karar.DOGRU, gerekce)

    kase_numarasi = (
        ilk_gecerli_telefon(firma_kasesi.telefonlar, yabanci) if firma_kasesi.var else None
    )
    if kase_numarasi is not None:
        gerekce = f"Firma kaşesinde geçerli numara var ({kase_numarasi}), dahili kabul edildi."
        return alan_sonucu(18, yetkili_telefonu, Karar.DOGRU, gerekce)

    gerekce = (
        f"{bicime_uymayanlar[0]!r} dahili numarası kabul edilemedi. "
        "Dahili numara için firma telefon alanında veya firma kaşesinde geçerli numara gerekir."
    )
    return alan_sonucu(18, yetkili_telefonu, Karar.YANLIS, gerekce)
