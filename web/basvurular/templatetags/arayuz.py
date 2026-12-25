"""Yalnız gösterim yardımcıları: öğrencinin 7 adımlık ilerlemesi ve EK-1 kâğıdındaki iş günü."""

from datetime import date

from django import template

from staj_denetim.takvim import is_gunleri

from ..models import Basvuru

register = template.Library()

ADIMLAR = (
    "EK-1 gönderildi",
    "Komisyon incelemesi",
    "Komisyon onayı",
    "Büroya gönderim",
    "Stajda",
    "Defter",
    "Tamamlandı",
)
D = Basvuru.Durum
# Durum başına tamamlanmış adım sayısı; sıradaki adım "şu an" olarak işaretlenir.
_TAMAMLANAN = {
    D.TASLAK: 0,
    D.ON_KONTROLDE: 1,
    D.DUZELTME_BEKLIYOR: 1,
    D.INCELEMEDE: 1,
    D.ONAYLANDI: 3,
    D.BUROYA_GONDERILDI: 4,
    D.KABUL_BELGESI_YUKLENDI: 4,
    D.STAJDA: 4,
    D.DEFTER_YUKLENDI: 5,
    D.DEFTER_DUZELTME: 5,
    D.SICIL_YUKLENDI: 6,
    D.TAMAMLANDI: 7,
    D.AKTARILDI: 7,
}


@register.simple_tag
def adimlar(basvuru: Basvuru) -> dict[str, object]:
    biten = _TAMAMLANAN.get(basvuru.durum, 0)
    return {
        "biten": biten,
        "toplam": len(ADIMLAR),
        "liste": [
            {"ad": ad, "hal": "bitti" if i < biten else "simdi" if i == biten else "sirada"}
            for i, ad in enumerate(ADIMLAR)
        ],
    }


@register.filter
def is_gunu(ilk: date | None, son: date | None) -> int | str:
    # K-07: onay kaydı olmadan cumartesi iş günü sayılmaz (büro Excel'iyle aynı hesap).
    return len(is_gunleri(ilk, son, cumartesi_sayilir=False)) if ilk and son else "—"
