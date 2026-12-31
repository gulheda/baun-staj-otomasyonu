"""Yalnız gösterim yardımcıları: öğrencinin 7 adımlık ilerlemesi ve EK-1 kâğıdındaki iş günü."""

import re

from django import template
from django.utils.html import conditional_escape, format_html
from django.utils.safestring import mark_safe

from staj_denetim.takvim import is_gunleri

from ..models import Basvuru

register = template.Library()
_KISA_GUNLER = ("Pzt", "Sal", "Çar", "Per", "Cum", "Cmt")

ADIMLAR = (
    "EK-1 gönderimi",
    "Komisyon incelemesi",
    "Komisyon onayı",
    "Büroya gönderim",
    "Stajda",
    "Defter",
    "Tamamlandı",
)
# Adım listesinde şimdiki ve sıradaki adımın altındaki kısa açıklama.
_ADIM_ACIKLAMA = (
    "EK-1 formunu doldurur, imzalatıp yükler ve gönderirsin.",
    "Komisyon EK-1'ini inceler; gerekirse düzeltme ister.",
    "Komisyon başvurunu onaylar.",
    "Komisyon başvurunu staj bürosuna gönderir.",
    "İşyerinden aldığın kabul belgesini yüklersin; stajın başlangıç tarihinde başlar.",
    "Staj bitince defterini PDF olarak yüklersin, komisyon okur.",
    "Defter onaylanıp sicil fişi gelince stajın tamamlanır.",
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
    D.REDDEDILDI: 1,
    D.IPTAL: 3,
}


# Yol çizgisinde şimdiki adımın altındaki "şimdi ne yapmalısın" metni.
_SIMDI = {
    D.TASLAK: "EK-1 formunu doldur, imzalı nüshayı yükleyip başvurunu gönder.",
    D.ON_KONTROLDE: "EK-1 ön kontrolden geçiyor. Sonuç bu sayfada görünecek.",
    D.DUZELTME_BEKLIYOR: "Düzeltme notunu oku, EK-1'i düzeltip yeniden gönder.",
    D.INCELEMEDE: "Komisyon EK-1'ini inceliyor. Senden bir şey beklenmiyor.",
    D.ONAYLANDI: "Başvurun onaylandı. Islak imzalı aslı bölüm sekreterliğine ver.",
    D.BUROYA_GONDERILDI: "İşyerinden aldığın kabul belgesini yükle.",
    D.KABUL_BELGESI_YUKLENDI: "Kabul belgen alındı. Staj başlangıç tarihinde işyerinde ol.",
    D.STAJDA: "Stajın sürüyor. Bitince staj defterini PDF olarak yükle.",
    D.DEFTER_YUKLENDI: "Komisyon staj defterini okuyor.",
    D.DEFTER_DUZELTME: "Defter düzeltme notlarına bak, düzeltip yeniden yükle.",
    D.SICIL_YUKLENDI: "Defterin onaylandı. Sicil fişi bekleniyor.",
    D.REDDEDILDI: "Başvurun reddedildi. Yeni başvuru açabilirsin.",
    D.IPTAL: "Başvurun iptal edildi. Yeni başvuru açabilirsin.",
}
_SORUNLU = {D.DUZELTME_BEKLIYOR, D.DEFTER_DUZELTME, D.REDDEDILDI, D.IPTAL}


@register.simple_tag
def adimlar(basvuru: Basvuru) -> dict[str, object]:
    biten = _TAMAMLANAN.get(basvuru.durum, 0)
    # W-41 UX2: reddedilen/iptal edilen başvuruda "şimdi" adımı yoktur; süreç durmuştur.
    kapali = basvuru.durum in (D.REDDEDILDI, D.IPTAL)
    form = basvuru.form_adi
    return {
        "biten": biten,
        "kapali": kapali,
        "toplam": len(ADIMLAR),
        "oran": round(biten / len(ADIMLAR) * 100),
        "sorun": basvuru.durum in _SORUNLU,
        "metin": _SIMDI.get(basvuru.durum, ""),
        "liste": [
            {
                # Dönem stajında kâğıt EK-1A'dır.
                "ad": ad.replace("EK-1", form),
                "hal": "bitti" if i < biten else "simdi" if i == biten and not kapali else "sirada",
                "aciklama": _ADIM_ACIKLAMA[i].replace("EK-1", form),
            }
            for i, ad in enumerate(ADIMLAR)
        ],
    }


@register.filter
def is_gunu(basvuru: Basvuru) -> int | str:
    ek1 = getattr(basvuru, "ek1_formu", None)
    ilk = (ek1 and ek1.baslangic) or basvuru.baslangic_tarihi
    son = (ek1 and ek1.bitis) or basvuru.bitis_tarihi
    # K-38: cumartesi beyanla sayılır (büro Excel'iyle aynı hesap).
    # Dönem stajında yalnız EK-1A'da işaretli günler sayılır.
    gunler = basvuru.staj_gunleri
    cumartesi = basvuru.cumartesi_sayilir
    return len(is_gunleri(ilk, son, cumartesi, staj_gunleri=gunler)) if ilk and son else "—"


@register.filter
def staj_gunleri_metni(basvuru: Basvuru) -> str:
    """Dönem stajında işaretli günlerin kısa adları ("Pzt · Çar · Cum"); yaz stajında boş."""
    gunler = basvuru.staj_gunleri
    return " · ".join(_KISA_GUNLER[g] for g in gunler) if gunler else ""


@register.filter
def vurgula(baslik: str, vurgu: str) -> str:
    """Başlıkta `vurgu` geçen son yeri <em> ile sarar (pembe vurgu kelimesi); metin kaçışlanır."""
    baslik = str(baslik)
    i = baslik.rfind(vurgu) if vurgu else -1
    html = (
        format_html("{}<em>{}</em>{}", baslik[:i], vurgu, baslik[i + len(vurgu):])
        if i >= 0
        else conditional_escape(baslik)
    )
    # Dev başlıkta "EK-1" tirede bölünmesin.
    return mark_safe(re.sub(r"EK-1[^\s<]*", r'<span class="bitisik">\g<0></span>', html))


_DURUM_KODU = re.compile(r"\b(" + "|".join(sorted(D.values, key=len, reverse=True)) + r")\b")


@register.filter
def durum_adlari(metin: str) -> str:
    """Geçmiş kaydındaki "STAJDA → DEFTER_YUKLENDI" gibi kodları okunur durum adına çevirir."""
    return _DURUM_KODU.sub(lambda m: str(D(m[1]).label), metin)


_KAYNAK = {"KURAL": "Kural", "MODEL": "Model", "MODEL_PDF": "Model · PDF", "HOCA": "Hoca"}


@register.filter
def karar_kaynagi(karar_turu: str) -> str:
    return _KAYNAK.get(karar_turu, karar_turu)


_KARAR = {
    "DOGRU": "Uygun", "YANLIS": "Uygun değil", "BELIRSIZ": "Belirsiz", "KAPSAM_DISI": "Kapsam dışı",
}


@register.filter
def karar_adi(karar: str) -> str:
    return _KARAR.get(karar, karar)
