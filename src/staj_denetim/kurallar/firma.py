from staj_denetim.dogrulayicilar import bos_mu, eh_coz, telefonlari_ayir
from staj_denetim.kurallar.kase import (
    KaseOkumasi,
    alan_sonucu,
    bos_iletisim_sonucu,
    eposta_sonucu,
    ilk_gecerli_telefon,
)
from staj_denetim.sonuc import Karar, KuralSonucu


def dolu_alan_sonucu(madde: int, alan: str, deger: str | None) -> KuralSonucu:
    if bos_mu(deger):
        return alan_sonucu(madde, deger, Karar.YANLIS, f"{alan} alanı boş.")
    return alan_sonucu(madde, deger, Karar.DOGRU, f"{alan} alanı doldurulmuş.")


def madde_5(firma_adi: str | None) -> KuralSonucu:
    return dolu_alan_sonucu(5, "Firma adı", firma_adi)


def madde_6(faaliyet_alani: str | None) -> KuralSonucu:
    return dolu_alan_sonucu(6, "Faaliyet alanı", faaliyet_alani)


def madde_7(
    firma_telefonu: str | None, firma_kasesi: KaseOkumasi, yurt_disi: str | None = None
) -> KuralSonucu:
    if bos_mu(firma_telefonu):
        return bos_iletisim_sonucu(7, firma_telefonu, "firma", "telefon", firma_kasesi)

    yabanci = eh_coz(yurt_disi) is True
    gecerli = ilk_gecerli_telefon(telefonlari_ayir(firma_telefonu), yabanci)
    if gecerli is None:
        gerekce = "Geçerli firma telefonu bulunamadı. Cep, sabit, 850 veya 444 numarası gerekir."
        if yabanci:
            gerekce += " Yurt dışındaki firma için ülke koduyla (+49 …) yazın."
        return alan_sonucu(7, firma_telefonu, Karar.YANLIS, gerekce)

    gerekce = f"{gecerli!r} telefon biçimine uyuyor."
    return alan_sonucu(7, firma_telefonu, Karar.DOGRU, gerekce)


def madde_8(firma_epostasi: str | None, firma_kasesi: KaseOkumasi) -> KuralSonucu:
    return eposta_sonucu(8, firma_epostasi, "firma", firma_kasesi)
