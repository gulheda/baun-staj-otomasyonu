from collections.abc import Collection, Iterator
from datetime import date, timedelta
from functools import lru_cache
from importlib.resources import files

import holidays
import yaml

type _Pencereler = dict[int, tuple[date, date | None]]


def _staj_pencerelerini_yukle() -> tuple[_Pencereler, _Pencereler, _Pencereler]:
    kaynak = files("staj_denetim").joinpath("veri", "akademik_takvim.yaml")
    with kaynak.open(encoding="utf-8") as dosya:
        takvim = yaml.safe_load(dosya)
    basvuru = {
        yil: (veri["baslangic"], veri["bitis"])
        for yil, veri in takvim["yaz_basvuru_penceresi"].items()
    }
    yaz = {
        yil: (veri["baslangic"], veri["bitis"])
        for yil, veri in takvim["yaz_staj_penceresi"].items()
    }
    # K-29/K-A16: dönem stajı güz başlangıcından bahar finallerinin sonuna kadar,
    # yarıyıl tatili dahil. "2024-25" kaydındaki guz_baslangic 2025-26 yılını açar.
    yillar = takvim["egitim_yillari"]
    donem = {}
    for ad, veri in yillar.items():
        yil = int(ad[:4]) + 1
        if veri.get("guz_baslangic"):
            sonraki = yillar.get(f"{yil}-{(yil + 1) % 100:02d}")
            donem[yil] = (veri["guz_baslangic"], sonraki and sonraki["bahar_final"]["bitis"])
    return yaz, donem, basvuru


_STAJ_PENCERELERI, _DONEM_PENCERELERI, _BASVURU_PENCERELERI = _staj_pencerelerini_yukle()


def takvim_son_gunu() -> date:
    """Takvimde bitişi bilinen son staj günü; sonrası için başvuru denetlenemez (W-41 K7)."""
    bitisler = [son for _, son in (*_STAJ_PENCERELERI.values(), *_DONEM_PENCERELERI.values())]
    return max(son for son in bitisler if son is not None)


def yaz_basvuru_penceresi(yil: int) -> tuple[date, date | None]:
    """Komisyonun duyurduğu yaz stajı başvuru günleri; yıl girilmemişse KeyError."""
    return _BASVURU_PENCERELERI[yil]


def staj_penceresi(yil: int) -> tuple[date, date | None]:
    return _STAJ_PENCERELERI[yil]


def donem_staj_penceresi(baslangic: date) -> tuple[date, date | None]:
    """Başlangıcın düştüğü eğitim yılının dönem penceresi; takvim yoksa KeyError."""
    # Eylülden önceki başlangıç önceki eğitim yılına aittir; yaz ayları iki pencerenin dışında.
    return _DONEM_PENCERELERI[baslangic.year if baslangic.month >= 9 else baslangic.year - 1]


@lru_cache(maxsize=32)
def _tatiller(yil: int) -> tuple[dict[date, str], dict[date, str]]:
    takvim = holidays.TR(years=yil, language="tr", categories=holidays.PUBLIC)
    tam = dict(takvim)
    yarim = {}
    if holidays.HALF_DAY in takvim.supported_categories:
        yarim = dict(holidays.TR(years=yil, language="tr", categories=holidays.HALF_DAY))

    # Pakette eksik kalan arifeleri bayramın ilk tam gününden türet.
    for gun, ad in tam.items():
        onceki = gun - timedelta(days=1)
        if onceki.year != yil or onceki in tam or onceki in yarim:
            continue
        for bayram in ("Ramazan Bayramı", "Kurban Bayramı", "Cumhuriyet Bayramı"):
            if bayram in ad:
                yarim[onceki] = f"{bayram} arifesi"
                break
    return tam, yarim


def resmi_tatiller(yil: int) -> dict[date, str]:
    """Yalnızca tam gün tatilleri döndürür."""
    tam, _ = _tatiller(yil)
    return tam.copy()


def gun_dokumu(
    baslangic: date,
    bitis: date,
    cumartesi_sayilir: bool,
    yarim_gun_sayilir: bool = True,
    staj_gunleri: Collection[int] | None = None,
) -> Iterator[tuple[date, str | None]]:
    """Her tarih için sayılmama nedenini, iş günleri için None döndürür.

    staj_gunleri verilirse (dönem stajı, 0=Pazartesi) yalnız bu hafta günleri sayılır.
    K-38: arife ve 28 Ekim gibi yarım günler varsayılan olarak tam iş günü sayılır.
    """
    for fark in range((bitis - baslangic).days + 1):
        gun = baslangic + timedelta(days=fark)
        tam, yarim = _tatiller(gun.year)
        neden = tam.get(gun)
        if not neden and not yarim_gun_sayilir and gun in yarim:
            neden = f"{yarim[gun]} (yarım gün)"
        if not neden and staj_gunleri is not None:
            if gun.weekday() not in staj_gunleri:
                neden = "staj günü değil"
            elif gun.weekday() == 5 and not cumartesi_sayilir:
                neden = "cumartesi"  # işaretli olsa da "cumartesi çalışılıyor" beyanı gerekir
        elif not neden:
            if gun.weekday() == 6:
                neden = "pazar"
            elif gun.weekday() == 5 and not cumartesi_sayilir:
                neden = "cumartesi"
        yield gun, neden


def is_gunleri(
    baslangic: date,
    bitis: date,
    cumartesi_sayilir: bool,
    yarim_gun_sayilir: bool = True,
    staj_gunleri: Collection[int] | None = None,
) -> list[date]:
    dokum = gun_dokumu(baslangic, bitis, cumartesi_sayilir, yarim_gun_sayilir, staj_gunleri)
    return [gun for gun, neden in dokum if neden is None]
