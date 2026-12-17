from datetime import date

from staj_denetim.dogrulayicilar import (
    ad_soyad_gecerli,
    bos_mu,
    eposta_gecerli,
    ogrenci_no_gecerli,
    tc_kimlik_hatasi,
    telefon_turu,
)
from staj_denetim.kurallar.temel import sonuc
from staj_denetim.sonuc import Karar, KuralSonucu


def madde_1(ogrenci_no: str | None, bugun: date) -> KuralSonucu:
    gecerli, gerekce = ogrenci_no_gecerli(ogrenci_no, bugun)
    return sonuc(1, Karar.DOGRU if gecerli else Karar.YANLIS, gerekce, {})


def madde_2(ad_soyad: str | None) -> KuralSonucu:
    gecerli, gerekce = ad_soyad_gecerli(ad_soyad)
    return sonuc(2, Karar.DOGRU if gecerli else Karar.YANLIS, gerekce, {})


def madde_3(tc: str | None, uyruk: str | None) -> KuralSonucu:
    hata = tc_kimlik_hatasi(tc)
    if hata is not None:
        return sonuc(3, Karar.YANLIS, hata, {})
    if (tc or "").lstrip().startswith("99"):
        if bos_mu(uyruk):
            return sonuc(
                3, Karar.YANLIS, "Numara 99 ile başlıyor, uyruk yazılmamış (alan boş).", {}
            )
        return sonuc(3, Karar.DOGRU, "Numaranın doğrulama haneleri geçerli ve uyruk yazılmış.", {})
    return sonuc(3, Karar.DOGRU, "T.C. kimlik numarasının iki doğrulama hanesi de geçerli.", {})


def madde_4(eposta: str | None, telefon: str | None) -> KuralSonucu:
    hatalar = []
    if bos_mu(eposta):
        hatalar.append("E-posta yazılmamış (alan boş).")
    elif not eposta_gecerli(eposta):
        hatalar.append("E-posta adresi beklenen biçime uymuyor.")

    tur = telefon_turu(telefon)
    if bos_mu(telefon):
        hatalar.append("Öğrenciye ait telefon yazılmamış (alan boş).")
    elif tur == "sabit":
        hatalar.append("Sabit hat yazılmış. Öğrenci için cep telefonu gereklidir.")
    elif tur != "cep":
        hatalar.append("Öğrenci telefonu 5 ile başlayan 10 haneli bir cep telefonu olmalıdır.")

    kanit = {"telefon_turu": tur}
    if hatalar:
        return sonuc(4, Karar.YANLIS, " ".join(hatalar), kanit)
    return sonuc(4, Karar.DOGRU, "E-posta ve cep telefonu beklenen biçime uyuyor.", kanit)
