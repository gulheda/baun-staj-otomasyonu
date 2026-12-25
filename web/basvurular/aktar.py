from collections.abc import Iterator
from uuid import uuid4

from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.db.models import OuterRef, QuerySet, Subquery
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from staj_denetim.takvim import is_gunleri

from .belgeler import belge_islemi, excel_dosyasi
from .forms import AktarimSecimFormu
from .komisyon import komisyon_uyesi_gerekli
from .models import Basvuru, GonderimPaketi

_BASLIKLAR = (
    "Sıra", "Öğrenci No", "Ad Soyad", "Staj Türü", "Başlangıç", "Bitiş", "İş Günü",
    "Firma Adı", "Tamamlanma Tarihi",
)


def _tamamlanan_basvurular() -> QuerySet[Basvuru]:
    tamamlanma = Basvuru.history.model.objects.filter(
        id=OuterRef("pk"), durum=Basvuru.Durum.TAMAMLANDI,
        history_change_reason=f"{Basvuru.Durum.SICIL_YUKLENDI} → {Basvuru.Durum.TAMAMLANDI}",
    ).values("history_date__date")[:1]
    return (
        Basvuru.objects.filter(durum=Basvuru.Durum.TAMAMLANDI)
        .select_related("ogrenci", "ek1_formu")
        .only(
            "staj_turu", "firma_adi", "baslangic_tarihi", "bitis_tarihi", "durum",
            "ogrenci__first_name", "ogrenci__last_name", "ogrenci__ogrenci_no",
            "ek1_formu__ogrenci_no", "ek1_formu__ad_soyad", "ek1_formu__firma_adi",
            "ek1_formu__baslangic", "ek1_formu__bitis",
        )
        .annotate(tamamlanma_tarihi=Subquery(tamamlanma))
        .order_by("pk")
    )


def _excel_satirlari(basvurular: list[Basvuru]) -> Iterator[tuple[object, ...]]:
    for sira, basvuru in enumerate(basvurular, start=1):
        ek1 = getattr(basvuru, "ek1_formu", None)
        ogrenci = basvuru.ogrenci
        ilk = (ek1 and ek1.baslangic) or basvuru.baslangic_tarihi
        son = (ek1 and ek1.bitis) or basvuru.bitis_tarihi
        # K-07: onay kaydı olmadan cumartesi iş günü sayılmaz.
        gun_sayisi = len(is_gunleri(ilk, son, cumartesi_sayilir=False)) if ilk and son else None
        tamamlanma = basvuru.tamamlanma_tarihi
        yield (
            sira,
            (ek1 and ek1.ogrenci_no) or ogrenci.ogrenci_no,
            (ek1 and ek1.ad_soyad) or ogrenci.get_full_name(),
            basvuru.get_staj_turu_display(),
            ilk.strftime("%d.%m.%Y") if ilk else None,
            son.strftime("%d.%m.%Y") if son else None,
            gun_sayisi,
            (ek1 and ek1.firma_adi) or basvuru.firma_adi,
            tamamlanma.strftime("%d.%m.%Y") if tamamlanma else None,
        )


def _sayfa(request: HttpRequest, hata: str = "", *, durum_kodu: int = 200) -> HttpResponse:
    return render(
        request,
        "basvurular/aktar.html",
        {
            "basvurular": _tamamlanan_basvurular(),
            "secilenler": request.POST.getlist("basvurular"),
            "paketler": GonderimPaketi.objects.filter(tur=GonderimPaketi.Tur.AKTARIM),
            "hata": hata,
        },
        status=durum_kodu,
    )


@login_required
@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def secim(request: HttpRequest) -> HttpResponse:
    komisyon_uyesi_gerekli(request.user)
    if request.method != "POST":
        return _sayfa(request)

    islem = request.POST.get("islem")
    if islem not in {"excel", "aktar"}:
        return HttpResponseBadRequest("Geçersiz işlem.")

    paket = GonderimPaketi(tur=GonderimPaketi.Tur.AKTARIM, olusturan=request.user)
    with belge_islemi(paket):
        form = AktarimSecimFormu(request.POST)
        basvurular = _tamamlanan_basvurular() if islem == "excel" else Basvuru.objects.filter(
            durum=Basvuru.Durum.TAMAMLANDI
        ).order_by("pk")
        form.fields["basvurular"].queryset = basvurular.select_for_update(of=("self",))
        if not form.is_valid():
            return _sayfa(request, form.errors["basvurular"][0], durum_kodu=400)
        basvurular = list(form.cleaned_data["basvurular"])
        if islem == "excel":
            excel = excel_dosyasi("Tamamlanan stajlar", _BASLIKLAR, _excel_satirlari(basvurular))
            paket.dosya.save(f"{uuid4()}.xlsx", ContentFile(excel))
            paket.basvurular.set(basvurular)
        else:
            for basvuru in basvurular:
                basvuru.aktar(request.user)
                basvuru.save(update_fields=["durum"])
    return redirect("aktar_secim")
