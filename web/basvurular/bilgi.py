"""Herkese açık "Staj bilgileri" sayfası (K-38): kurallar web/bilgi/staj_kurallari.md'den."""

from datetime import date

from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_safe

from staj_denetim.kurallar.tarihler import BASVURU_SURESI_GUN
from staj_denetim.takvim import staj_penceresi, yaz_basvuru_penceresi

from .models import STAJ_BURO_EPOSTA, BotSorusu

KURALLAR = settings.BASE_DIR / "bilgi" / "staj_kurallari.md"
BOLUM_SITESI = "https://ceng.balikesir.edu.tr"
_UPLOADS = "https://baunwebapi.balikesir.edu.tr/uploads/"
BELGELER = (
    ("Boş formlar", "Fakültenin kalite sayfası", "https://kalite.balikesir.edu.tr/formlar"),
    ("Akademik takvim", "Yılın kesin tarihleri", "https://oidb.balikesir.edu.tr/akademik-takvim"),
    ("Staj zorunluluk belgesi", "İşyeri isterse verilir · PDF", f"{_UPLOADS}1737451599930.pdf"),
    ("Staj defteri kapağı", "Defterin ilk sayfası · Word", f"{_UPLOADS}1737451725959.docx"),
    ("Staj defteri sayfası", "Her staj günü için en az bir tane · Word",
     f"{_UPLOADS}1737451849741.docx"),
    ("Staj sicil fişi", "Staj bitince işyeri doldurur · Word", f"{_UPLOADS}1737451671710.docx"),
    ("Staj Yönergesi", "Fakültenin yönergesi · PDF", f"{_UPLOADS}1737451478850.pdf"),
)


def konular(metin: str) -> list[tuple[str, list[str]]]:
    """Markdown'daki "## Başlık" ve "- madde" satırları: [(başlık, [madde, …]), …]."""
    sonuc: list[tuple[str, list[str]]] = []
    for satir in metin.splitlines():
        if satir.startswith("## "):
            sonuc.append((satir[3:].strip(), []))
        elif satir.startswith("- ") and sonuc:
            sonuc[-1][1].append(satir[2:].strip())
    return sonuc


def _basvuru_gunleri(yil: int) -> tuple[date | None, date | None]:
    try:
        return yaz_basvuru_penceresi(yil)
    except KeyError:
        return None, None


def _yaz_staji(bugun: date) -> dict[str, object]:
    """Başvuru ve staj günleri akademik takvimden; girilmemişse "komisyon duyurur" (W-41 E3)."""
    yil = bugun.year
    acilis, kapanis = _basvuru_gunleri(yil)
    # Yıl girilmemişse temmuz ortasından sonra gelecek yılın yaz stajı gösterilir.
    if bugun > (kapanis or date(yil, 7, 15)):
        yil += 1
        acilis, kapanis = _basvuru_gunleri(yil)
    try:
        ilk, son = staj_penceresi(yil)
    except KeyError:
        ilk = son = None
    return {"yil": yil, "acilis": acilis, "kapanis": kapanis, "ilk": ilk, "son": son}


@require_safe
def bilgi(request: HttpRequest) -> HttpResponse:
    return render(
        request,
        "basvurular/bilgi.html",
        {
            "sure": BASVURU_SURESI_GUN,
            "yaz": _yaz_staji(timezone.localdate()),
            "konular": konular(KURALLAR.read_text(encoding="utf-8")),
            "belgeler": BELGELER,
            # Yalnız komisyonun yayımladığı SSS: öğrenci sorularından gelenler girişle (/sss/).
            "sorular": BotSorusu.yayimlanan().filter(soran__isnull=True),
            "buro": STAJ_BURO_EPOSTA,
            "bolum_sitesi": BOLUM_SITESI,
        },
    )
