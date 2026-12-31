from collections.abc import Iterator
from uuid import uuid4

from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q, QuerySet, Subquery
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from staj_denetim.takvim import is_gunleri

from .belgeler import belge_islemi, excel_dosyasi
from .forms import AktarimPaketiFormu, AktarimSecimFormu
from .komisyon import komisyon_uyesi_gerekli
from .models import Basvuru, BelgeErisimKaydi, GonderimPaketi

_BASLIKLAR = (
    "Sıra", "Öğrenci No", "Ad Soyad", "Staj Türü", "Başlangıç", "Bitiş", "Kabul Edilen Gün",
    "Firma Adı", "Tamamlanma Tarihi", "Staj I Kabul Edilen Gün",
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
            "eski_staj1", "eski_staj1_gun",
            "ogrenci__first_name", "ogrenci__last_name", "ogrenci__ogrenci_no",
            "ek1_formu__ogrenci_no", "ek1_formu__ad_soyad", "ek1_formu__firma_adi",
            "ek1_formu__baslangic", "ek1_formu__bitis", "ek1_formu__staj_gunleri",
            "ek1_formu__cumartesi",
        )
        .annotate(tamamlanma_tarihi=Subquery(tamamlanma))
        .order_by("pk")
    )


def _excel_satirlari(basvurular: list[Basvuru]) -> Iterator[tuple[object, ...]]:
    for sira, basvuru in enumerate(basvurular, start=1):
        ek1 = getattr(basvuru, "ek1_formu", None)
        ilk = (ek1 and ek1.baslangic) or basvuru.baslangic_tarihi
        son = (ek1 and ek1.bitis) or basvuru.bitis_tarihi
        # K-38: cumartesi beyanla sayılır; dönem stajında seçili günler.
        gunler = basvuru.staj_gunleri
        gun_sayisi = None
        if ilk and son:
            # K-39: kabul edilen gün = staj iş günleri − komisyonun onayladığı rapor günleri.
            gun_sayisi = len(
                is_gunleri(ilk, son, basvuru.cumartesi_sayilir, staj_gunleri=gunler)
            ) - basvuru.tamamlanacak_gun
        tamamlanma = basvuru.tamamlanma_tarihi
        yield (
            sira,
            basvuru.ogrenci_numarasi,
            basvuru.ogrenci_adi,
            basvuru.get_staj_turu_display(),
            ilk.strftime("%d.%m.%Y") if ilk else None,
            son.strftime("%d.%m.%Y") if son else None,
            gun_sayisi,
            (ek1 and ek1.firma_adi) or basvuru.firma_adi,
            tamamlanma.strftime("%d.%m.%Y") if tamamlanma else None,
            basvuru.eski_staj1_gun if basvuru.eski_staj1 else None,
        )


def _sayfa(request: HttpRequest, hata: str = "", *, durum_kodu: int = 200) -> HttpResponse:
    return render(
        request,
        "basvurular/aktar.html",
        {
            "basvurular": _tamamlanan_basvurular(),
            "secilenler": request.POST.getlist("basvurular"),
            "paketler": GonderimPaketi.objects.filter(tur=GonderimPaketi.Tur.AKTARIM).annotate(
                indirildi=Exists(BelgeErisimKaydi.objects.filter(paket_id=OuterRef("pk"))),
                basvuru_sayisi=Count("basvurular"),
                tamamlanan_sayisi=Count(
                    "basvurular", filter=Q(basvurular__durum=Basvuru.Durum.TAMAMLANDI)
                ),
            ),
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
    if islem == "aktar":
        return _paketi_aktar(request)
    if islem != "excel":
        return HttpResponseBadRequest("Geçersiz işlem.")

    paket = GonderimPaketi(tur=GonderimPaketi.Tur.AKTARIM, olusturan=request.user)
    with belge_islemi(paket):
        form = AktarimSecimFormu(request.POST)
        form.fields["basvurular"].queryset = _tamamlanan_basvurular().select_for_update(
            of=("self",)
        )
        if not form.is_valid():
            return _sayfa(request, form.errors["basvurular"][0], durum_kodu=400)
        basvurular = list(form.cleaned_data["basvurular"])
        excel = excel_dosyasi("Tamamlanan stajlar", _BASLIKLAR, _excel_satirlari(basvurular))
        paket.dosya.save(f"{uuid4()}.xlsx", ContentFile(excel))
        paket.basvurular.set(basvurular)
    return redirect("aktar_secim")


@transaction.atomic
def _paketi_aktar(request: HttpRequest) -> HttpResponse:
    form = AktarimPaketiFormu(request.POST)
    if not form.is_valid():
        return _sayfa(request, form.errors["paket"][0], durum_kodu=400)
    paket = form.cleaned_data["paket"]
    if not paket.erisim_kayitlari.exists():
        return _sayfa(request, "Önce bu paketin Excel dosyasını indirin.", durum_kodu=400)

    basvurular = list(paket.basvurular.select_for_update().order_by("pk"))
    if "basvurular" in request.POST and set(request.POST.getlist("basvurular")) != {
        str(basvuru.pk) for basvuru in basvurular
    }:
        return _sayfa(request, "Seçim bu aktarım paketiyle eşleşmiyor.", durum_kodu=400)
    if not basvurular or any(b.durum != Basvuru.Durum.TAMAMLANDI for b in basvurular):
        return _sayfa(
            request, "Paketteki başvuruların hepsi tamamlanmış olmalıdır.", durum_kodu=409
        )
    for basvuru in basvurular:
        basvuru.aktar(request.user)
        basvuru.save(update_fields=["durum"])
    return redirect("aktar_secim")
