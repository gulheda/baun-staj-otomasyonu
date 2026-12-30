"""Herkese açık "Staj bilgileri" sayfası (K-38): kurallar web/bilgi/staj_kurallari.md'den."""

from datetime import date

from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_safe

from staj_denetim.kurallar.tarihler import BASVURU_SURESI_GUN
from staj_denetim.takvim import staj_penceresi

from .models import STAJ_BURO_EPOSTA, BotSorusu

KURALLAR = settings.BASE_DIR / "bilgi" / "staj_kurallari.md"
# Yaz stajı başvuru penceresi (K-06): 1 Haziran – 15 Temmuz; staj tarihleri akademik takvimden.
YAZ_BASVURU = ((6, 1), (7, 15))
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


def _yaz_staji(bugun: date) -> dict[str, object]:
    yil = bugun.year + (bugun > date(bugun.year, *YAZ_BASVURU[1]))
    try:
        ilk, son = staj_penceresi(yil)
    except KeyError:
        ilk = son = None
    return {
        "yil": yil,
        "acilis": date(yil, *YAZ_BASVURU[0]),
        "kapanis": date(yil, *YAZ_BASVURU[1]),
        "ilk": ilk,
        "son": son,
    }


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
            "sorular": BotSorusu.objects.filter(
                soran__isnull=True, sss=True, durum__in=BotSorusu.SSS_DURUMLARI
            ),
            "buro": STAJ_BURO_EPOSTA,
            "bolum_sitesi": BOLUM_SITESI,
        },
    )
