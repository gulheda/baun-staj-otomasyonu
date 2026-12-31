import re
from collections.abc import Collection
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

GUN_ADLARI = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi")
# K-38: başvuru staj başlangıcından en az 10 gün önce (formda 20 yazsa da).
BASVURU_SURESI_GUN = 10
STAJ_IS_GUNU = 20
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


def donem_son_basvuru(baslangic: date) -> date:
    """K-30: stajın başladığı aydan bir önceki ayın 10'u (bu gün dahil)."""
    return (baslangic.replace(day=1) - timedelta(days=1)).replace(day=10)


def sure_eksikleri(basvuru_gunu: date, baslangic: date, donem_staji: bool) -> list[str]:
    """Tutmayan başvuru süresi şartları; dönem stajında 10 güne (K-38) ek olarak K-30."""
    eksikler = []
    if (baslangic - basvuru_gunu).days < BASVURU_SURESI_GUN:
        eksikler.append(f"En az {BASVURU_SURESI_GUN} gün gerekir.")
    if donem_staji and basvuru_gunu > (son := donem_son_basvuru(baslangic)):
        eksikler.append(f"Dönem stajında başvuru en geç {son:%d.%m.%Y} günü yapılmalıdır.")
    return eksikler


def madde_21(
    onay_tarihi: str,
    yukleme_tarihi: date,
    baslangic: str,
    donem_staji: bool = False,
    ilk_gonderim: date | None = None,
) -> KuralSonucu:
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

    # K-34: dönem stajında düzeltme sonrası yükleme süreyi yeniden başlatmaz.
    basvuru_gunu, ad = yukleme_tarihi, "Yükleme"
    if donem_staji and ilk_gonderim:
        basvuru_gunu, ad = ilk_gonderim, "İlk gönderim"
        kanit["ilk_gonderim"] = ilk_gonderim
    fark = (ilk - basvuru_gunu).days
    kanit["takvim_gunu"] = fark
    sure = f"{ad} ile staj başlangıcı arasındaki fark {fark} takvim günü."
    if eksikler := sure_eksikleri(basvuru_gunu, ilk, donem_staji):
        return sonuc(21, Karar.YANLIS, " ".join([sure, *eksikler]), kanit)
    return sonuc(21, Karar.DOGRU, f"Onay yüklemeyi geçmiyor. {sure}", kanit)


# K-31: ders/sınav günleri için otomatik karar yok; öğrenci beyanı ve hocanın elle kontrolü.
BITIS_BILINMIYOR = "Staj döneminin bitişi bilinmiyor, takvim henüz yayımlanmadı."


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
        return Karar.BELIRSIZ, BITIS_BILINMIYOR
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
    yarim_gun_sayilir: bool = True,
    donem_staji: bool = False,
    staj_gunleri: Collection[int] | None = None,
    pencere_serbest: bool = False,
) -> KuralSonucu:
    """staj_gunleri (dönem stajı, EK-1A): yalnız seçili hafta günleri sayılır, en az 3 gün.
    pencere_serbest: yalnız stajı kalmış öğrenci beyanı (K-39 eki), takvim penceresi aranmaz."""
    ilk, son = tarih_coz(baslangic).tarih, tarih_coz(bitis).tarih
    gunler = sorted(set(staj_gunleri)) if donem_staji and staj_gunleri is not None else None
    # K-38: cumartesi, öğrenci "işyeri cumartesi çalışıyor" (alan "E") beyan ettiyse sayılır;
    # dönem stajında ayrıca işaretli olmalı. Komisyon onayı gerekmez.
    cumartesi = eh_coz(cumartesi_alani) is True and (gunler is None or 5 in gunler)
    alan = (gun_sayisi_alani or "").strip()
    alan_dogru = re.fullmatch(r"20(?:\s+(?:gün|iş\s+günü))?", alan, re.IGNORECASE) is not None
    gerekceler = ["Gün sayısı alanı boş." if bos_mu(alan) else f"Formda “{alan}” yazıyor."]
    if not alan_dogru:
        gerekceler.append("Gün sayısı alanında 20 yazmalıdır.")

    pencere, aciklama = _pencere_karari(ilk, son, donem_staji)
    if pencere_serbest and ilk is not None:
        pencere = Karar.DOGRU
        aciklama = "Yalnız stajı kalmış öğrenci beyanı: yıl boyunca yapılabilir (transkript)."
    kanit: dict[str, Any] = {
        "cumartesi_sayilir": cumartesi,
        "yarim_gun_sayilir": yarim_gun_sayilir,
        "is_gunu_cumartesili": None,
        "is_gunu_cumartesisiz": None,
        "pencere_karari": pencere,
        "donem_staji": donem_staji,
        # W-41 Y1: yayımlanmamış takvim bitişi başvuruyu engellemez; komisyon maddede görür.
        "takvim_eksik": aciklama == BITIS_BILINMIYOR,
    }
    haftalik_dogru = True
    if gunler is not None:
        kanit["staj_gunleri"] = gunler
        # Beyan edilmeyen cumartesi haftalık 3 güne sayılmaz.
        haftalik = len([g for g in gunler if cumartesi or g != 5])
        if haftalik < 3:
            haftalik_dogru = False
            ek = " (cumartesi çalışma beyanı yok)" if 5 in gunler else ""
            gerekceler.append(
                f"Haftada {haftalik} gün sayılıyor{ek}; dönem stajında en az 3 gün."
            )
    if ilk is None or son is None:
        gerekceler.append(aciklama)
        gerekceler.append("Eksik veya geçersiz tarih nedeniyle iş günü sayısı hesaplanamadı.")
        karar = pencere if alan_dogru and haftalik_dogru else Karar.YANLIS
        return sonuc(26, karar, " ".join(gerekceler), kanit)

    sayilmayan = []
    sayi = 0
    for gun, neden in gun_dokumu(ilk, son, cumartesi, yarim_gun_sayilir, gunler):
        if neden is None:
            sayi += 1
        elif gunler is None or gun.weekday() in gunler:
            sayilmayan.append(f"{gun:%d.%m} {neden}")
    diger = len(is_gunleri(ilk, son, not cumartesi, yarim_gun_sayilir, gunler))
    dahil, haric = (sayi, diger) if cumartesi else (diger, sayi)
    kanit["is_gunu_cumartesili"] = dahil
    kanit["is_gunu_cumartesisiz"] = haric
    if gunler is None:
        gerekceler.append(
            f"{ilk:%d.%m.%Y}–{son:%d.%m.%Y} arası {sayi} iş günü. "
            f"Cumartesi sayılırsa {dahil}, sayılmazsa {haric} iş günü."
        )
    else:
        adlar = ", ".join(GUN_ADLARI[g] for g in gunler if g < len(GUN_ADLARI)) or "hiçbiri"
        gerekceler.append(
            f"{ilk:%d.%m.%Y}–{son:%d.%m.%Y} arası seçili günlerde ({adlar}) {sayi} staj günü. "
            f"Cumartesi sayılırsa {dahil}, sayılmazsa {haric} staj günü."
        )
    if sayi != STAJ_IS_GUNU:
        gerekceler.append(f"Staj tam {STAJ_IS_GUNU} iş günü olmalıdır.")
    if sayilmayan:
        gerekceler.append(f"Sayılmayan günler {', '.join(sayilmayan)}.")
    if not_metni := _pazar_notu(son):
        gerekceler.append(not_metni)

    gerekceler.append(aciklama)
    karar = pencere if alan_dogru and sayi == STAJ_IS_GUNU and haftalik_dogru else Karar.YANLIS
    return sonuc(26, karar, " ".join(gerekceler), kanit)
