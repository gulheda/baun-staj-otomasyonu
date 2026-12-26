import re
from datetime import date, timedelta
from typing import Any

from staj_denetim.dogrulayicilar import bos_mu, eh_coz, tarih_coz
from staj_denetim.kurallar.temel import sonuc
from staj_denetim.sonuc import Karar, KuralSonucu
from staj_denetim.takvim import (
    donem_staj_penceresi,
    gun_dokumu,
    is_gunleri,
    resmi_tatiller,
    staj_penceresi,
)

_AY_ADLARI = "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık".split()


def madde_12(baslangic: str, bitis: str) -> KuralSonucu:
    ilk, son = tarih_coz(baslangic), tarih_coz(bitis)
    kanit = {"baslangic": ilk.tarih, "bitis": son.tarih}
    if ilk.tarih is None:
        return sonuc(12, Karar.YANLIS, f"Başlangıç tarihi geçersiz. {ilk.hata}", kanit)
    if son.tarih is None:
        return sonuc(12, Karar.YANLIS, f"Bitiş tarihi geçersiz. {son.hata}", kanit)

    tarihler = f"Başlangıç {ilk.tarih:%d.%m.%Y}, bitiş {son.tarih:%d.%m.%Y}."
    if ilk.tarih >= son.tarih:
        return sonuc(12, Karar.YANLIS, f"{tarihler} Başlangıç bitişten önce olmalıdır.", kanit)
    return sonuc(12, Karar.DOGRU, f"{tarihler} Tarihler geçerli ve sıralı.", kanit)


def madde_21(onay_tarihi: str, yukleme_tarihi: date, baslangic: str) -> KuralSonucu:
    ilk = tarih_coz(baslangic).tarih
    onay = tarih_coz(onay_tarihi)
    kanit: dict[str, Any] = {
        "baslangic": ilk,
        "yukleme_tarihi": yukleme_tarihi,
        "onay_tarihi": onay.tarih,
    }
    if ilk is None:
        return sonuc(21, Karar.BELIRSIZ, "başlangıç okunamadı", kanit)
    if onay.tarih is None:
        return sonuc(21, Karar.YANLIS, f"Onay tarihi geçersiz. {onay.hata}", kanit)
    if onay.tarih > yukleme_tarihi:
        return sonuc(
            21,
            Karar.YANLIS,
            f"Onay tarihi ({onay.tarih:%d.%m.%Y}) yüklemeden ({yukleme_tarihi:%d.%m.%Y}) sonra.",
            kanit,
        )

    fark = (ilk - yukleme_tarihi).days
    kanit["takvim_gunu"] = fark
    sure = f"Yükleme ile staj başlangıcı arasındaki fark {fark} takvim günü."
    if fark < 20:
        return sonuc(21, Karar.YANLIS, f"{sure} En az 20 gün gerekir.", kanit)
    return sonuc(21, Karar.DOGRU, f"Onay yüklemeyi geçmiyor. {sure}", kanit)


# shortcut: EK-1A görevi gelene kadar dönem stajı yalnız pencere denetimidir; haftada 3 gün,
# ders/sınav günleri ve 20 ardışık iş günü kuralları dönem stajına göre uyarlanmadı.
def _pencere_karari(
    ilk: date | None, son: date | None, donem_staji: bool = False
) -> tuple[Karar, str]:
    if ilk is None:
        return Karar.BELIRSIZ, "Başlangıç tarihi okunamadı."
    try:
        acilis, kapanis = donem_staj_penceresi(ilk) if donem_staji else staj_penceresi(ilk.year)
    except KeyError:
        tur = "dönem stajı" if donem_staji else "yaz stajı"
        return Karar.BELIRSIZ, f"{ilk.year} için {tur} takvimi bulunamadı."
    if donem_staji and ilk < acilis:
        return Karar.YANLIS, f"Dönem stajı {acilis:%d.%m.%Y} güz başlangıcından önce başlayamaz."
    if ilk < acilis:
        return Karar.YANLIS, f"Staj {acilis:%d.%m.%Y} tarihinden önce başlayamaz."
    if son is None:
        return Karar.BELIRSIZ, "Bitiş tarihi okunamadı."
    if kapanis is None:
        return Karar.BELIRSIZ, "Staj döneminin bitişi bilinmiyor, takvim henüz yayımlanmadı."
    if son > kapanis and donem_staji:
        sinir = f"{kapanis:%d.%m.%Y} bahar finalleri sonundan"
        return Karar.YANLIS, f"Dönem stajı {sinir} sonra bitemez."
    if son > kapanis:
        guz = kapanis + timedelta(days=1)
        return Karar.YANLIS, f"Staj {guz:%d.%m.%Y} günü başlayan güz yarıyılından önce bitmeli."
    donem = "dönem stajı penceresinde" if donem_staji else "staj döneminde"
    return Karar.DOGRU, f"Tarihler {acilis:%d.%m.%Y}–{kapanis:%d.%m.%Y} {donem}."


def _pazar_notu(son: date) -> str:
    # Bitiş haftasının pazarına rastlayan bayramı aralıktaki günlerden ayrı belirt.
    for gun, ad in resmi_tatiller(son.year).items():
        if gun.weekday() == 6 and 0 < (gun - son).days <= 6:
            tarih = f"{gun.day} {_AY_ADLARI[gun.month - 1]}"
            return f"{tarih} ({ad}) staj aralığı dışında ve pazara denk geliyor."
    return ""


def madde_26(
    baslangic: str,
    bitis: str,
    gun_sayisi_alani: str,
    cumartesi_alani: str,
    yarim_gun_sayilir: bool = False,
    donem_staji: bool = False,
) -> KuralSonucu:
    ilk, son = tarih_coz(baslangic).tarih, tarih_coz(bitis).tarih
    cumartesi = eh_coz(cumartesi_alani) is True
    alan = (gun_sayisi_alani or "").strip()
    alan_dogru = re.fullmatch(r"20(?:\s+(?:gün|iş\s+günü))?", alan, re.IGNORECASE) is not None
    gerekceler = ["Gün sayısı alanı boş." if bos_mu(alan) else f"Formda “{alan}” yazıyor."]
    if not alan_dogru:
        gerekceler.append("Gün sayısı alanında 20 yazmalıdır.")

    pencere, aciklama = _pencere_karari(ilk, son, donem_staji)
    kanit: dict[str, Any] = {
        "cumartesi_sayilir": cumartesi,
        "yarim_gun_sayilir": yarim_gun_sayilir,
        "is_gunu_cumartesili": None,
        "is_gunu_cumartesisiz": None,
        "pencere_karari": pencere,
        "donem_staji": donem_staji,
    }
    if ilk is None or son is None:
        gerekceler.append(aciklama)
        gerekceler.append("Eksik veya geçersiz tarih nedeniyle iş günü sayısı hesaplanamadı.")
        karar = pencere if alan_dogru else Karar.YANLIS
        return sonuc(26, karar, " ".join(gerekceler), kanit)

    sayilmayan = []
    sayi = 0
    for gun, neden in gun_dokumu(ilk, son, cumartesi, yarim_gun_sayilir):
        if neden is None:
            sayi += 1
        else:
            sayilmayan.append(f"{gun:%d.%m} {neden}")
    diger = len(is_gunleri(ilk, son, not cumartesi, yarim_gun_sayilir))
    dahil, haric = (sayi, diger) if cumartesi else (diger, sayi)
    kanit["is_gunu_cumartesili"] = dahil
    kanit["is_gunu_cumartesisiz"] = haric
    gerekceler.append(
        f"{ilk:%d.%m.%Y}–{son:%d.%m.%Y} arası {sayi} iş günü. "
        f"Cumartesi sayılırsa {dahil}, sayılmazsa {haric} iş günü."
    )
    if sayi != 20:
        gerekceler.append("Staj tam 20 iş günü olmalıdır.")
    if sayilmayan:
        gerekceler.append(f"Sayılmayan günler {', '.join(sayilmayan)}.")
    if not_metni := _pazar_notu(son):
        gerekceler.append(not_metni)

    gerekceler.append(aciklama)
    karar = pencere if alan_dogru and sayi == 20 else Karar.YANLIS
    return sonuc(26, karar, " ".join(gerekceler), kanit)
