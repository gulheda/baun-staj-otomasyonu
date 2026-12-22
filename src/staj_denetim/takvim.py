from collections.abc import Iterator
from datetime import date, timedelta
from functools import lru_cache
from importlib.resources import files

import holidays
import yaml


def _staj_pencerelerini_yukle() -> dict[int, tuple[date, date | None]]:
    kaynak = files("staj_denetim").joinpath("veri", "akademik_takvim.yaml")
    with kaynak.open(encoding="utf-8") as dosya:
        pencereler = yaml.safe_load(dosya)["yaz_staj_penceresi"]
    return {yil: (veri["baslangic"], veri["bitis"]) for yil, veri in pencereler.items()}


_STAJ_PENCERELERI = _staj_pencerelerini_yukle()


def staj_penceresi(yil: int) -> tuple[date, date | None]:
    return _STAJ_PENCERELERI[yil]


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
    baslangic: date, bitis: date, cumartesi_sayilir: bool, yarim_gun_sayilir: bool = False
) -> Iterator[tuple[date, str | None]]:
    """Her tarih için sayılmama nedenini, iş günleri için None döndürür."""
    for fark in range((bitis - baslangic).days + 1):
        gun = baslangic + timedelta(days=fark)
        tam, yarim = _tatiller(gun.year)
        neden = tam.get(gun)
        if not neden and not yarim_gun_sayilir and gun in yarim:
            neden = f"{yarim[gun]} (yarım gün)"
        if not neden:
            if gun.weekday() == 6:
                neden = "pazar"
            elif gun.weekday() == 5 and not cumartesi_sayilir:
                neden = "cumartesi"
        yield gun, neden


def is_gunleri(
    baslangic: date, bitis: date, cumartesi_sayilir: bool, yarim_gun_sayilir: bool = False
) -> list[date]:
    dokum = gun_dokumu(baslangic, bitis, cumartesi_sayilir, yarim_gun_sayilir)
    return [gun for gun, neden in dokum if neden is None]
