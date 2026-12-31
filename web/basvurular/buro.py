from collections.abc import Iterator
from datetime import date
from uuid import uuid4

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.db import transaction
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

from staj_denetim.takvim import is_gunleri

from .belgeler import belge_islemi, excel_dosyasi
from .bildirimler import buro_adresi_izinli
from .forms import BuroFiltreFormu, BuroSecimFormu
from .komisyon import komisyon_uyesi_gerekli
from .models import Basvuru, Bildirim, GonderimPaketi, Kullanici

_BASLIKLAR = (
    "Sıra", "Öğrenci No", "Ad Soyad", "T.C. Kimlik No", "Uyruk", "E-posta", "Telefon",
    "Staj Türü", "Başlangıç", "Bitiş", "İş Günü", "Firma Adı", "Firma Telefonu",
    "Firma E-postası", "Yetkili Ad Soyad", "Yetkili Unvan", "Cumartesi", "Ücret", "Yurt Dışı",
)


def _tarih(tarih: date | None) -> str | None:
    return tarih.strftime("%d.%m.%Y") if tarih else None


def _ek1_kimlik_numarasi(basvuru: Basvuru) -> str:
    ek1 = getattr(basvuru, "ek1_formu", None)
    if ek1 is None:
        return ""
    numara, _, _ = ek1.tc_kimlik.partition("/")
    return ILLEGAL_CHARACTERS_RE.sub("", numara).strip()


def _excel_satirlari(basvurular: list[Basvuru]) -> Iterator[tuple[object, ...]]:
    for sira, basvuru in enumerate(basvurular, start=1):
        ek1 = basvuru.ek1_formu
        ogrenci = basvuru.ogrenci
        ilk = ek1.baslangic or basvuru.baslangic_tarihi
        son = ek1.bitis or basvuru.bitis_tarihi
        # K-38: cumartesi beyanla sayılır; dönem stajında yalnız EK-1A'da işaretli günler.
        gunler = basvuru.staj_gunleri
        gun_sayisi = None
        if ilk and son:
            # K-39: onaylı rapor günleri düşülür (büroya gidişte genellikle sıfır).
            gun_sayisi = len(
                is_gunleri(ilk, son, basvuru.cumartesi_sayilir, staj_gunleri=gunler)
            ) - basvuru.tamamlanacak_gun
        yield (
            sira,
            basvuru.ogrenci_numarasi,
            basvuru.ogrenci_adi,
            _ek1_kimlik_numarasi(basvuru),
            ek1.uyruk,
            ek1.eposta or ogrenci.email,
            ek1.telefon,
            basvuru.get_staj_turu_display(),
            _tarih(ilk),
            _tarih(son),
            gun_sayisi,
            ek1.firma_adi or basvuru.firma_adi,
            ek1.firma_telefonu,
            ek1.firma_epostasi,
            ek1.yetkili_ad_soyad,
            ek1.yetkili_unvan,
            ek1.cumartesi,
            ek1.ucret,
            ek1.yurt_disi,
        )


def _basvurulari_ilerlet(basvurular: list[Basvuru], yapan: Kullanici) -> None:
    for basvuru in basvurular:
        basvuru.buroya_gonder(yapan)
        basvuru.save(update_fields=["durum"])


def _buro_sayfasi(request: HttpRequest, hata: str = "", *, durum_kodu: int = 200) -> HttpResponse:
    filtre = BuroFiltreFormu(request.GET)
    basvurular = (
        Basvuru.objects.filter(durum=Basvuru.Durum.ONAYLANDI)
        .select_related("ogrenci", "ek1_formu")
        .order_by("baslangic_tarihi", "pk")
    )
    if filtre.is_valid():
        basvurular = basvurular.filter(**{k: v for k, v in filtre.cleaned_data.items() if v})
    else:
        basvurular = basvurular.none()
    eksik_ek1_basvurulari = {b.pk for b in basvurular if not _ek1_kimlik_numarasi(b)}
    return render(
        request,
        "basvurular/buro.html",
        {
            "filtre": filtre,
            "basvurular": basvurular,
            "eksik_ek1_basvurulari": eksik_ek1_basvurulari,
            "secilebilir_basvuru_var": len(eksik_ek1_basvurulari) < len(basvurular),
            "secilenler": request.POST.getlist("basvurular"),
            "paketler": GonderimPaketi.objects.filter(tur=GonderimPaketi.Tur.BURO)
            .select_related("bildirim"),
            "buro_eposta": settings.BURO_EPOSTA,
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
        return _buro_sayfasi(request)

    islem = request.POST.get("islem")
    if islem not in {"excel", "gonder"}:
        return HttpResponseBadRequest("Geçersiz işlem.")
    adres = settings.BURO_EPOSTA if islem == "gonder" else ""
    if islem == "gonder" and not buro_adresi_izinli(adres):
        hata = (
            "Büro adresi izin verilen üniversite alan adında olmalıdır."
            if adres else "Büro adresi ayarlanmamış; Excel'i indirip iletebilirsiniz."
        )
        return _buro_sayfasi(request, hata, durum_kodu=400)

    paket = GonderimPaketi(olusturan=request.user, alici_eposta=adres)
    with belge_islemi(paket):
        form = BuroSecimFormu(request.POST)
        form.fields["basvurular"].queryset = (
            Basvuru.objects.select_for_update(of=("self",))
            .filter(durum=Basvuru.Durum.ONAYLANDI)
            .select_related("ogrenci", "ek1_formu")
            .order_by("pk")
        )
        if not form.is_valid():
            return _buro_sayfasi(request, form.errors["basvurular"][0], durum_kodu=400)

        basvurular = list(form.cleaned_data["basvurular"])
        if any(not _ek1_kimlik_numarasi(b) for b in basvurular):
            return _buro_sayfasi(request, "EK-1 formu eksik.", durum_kodu=400)
        excel = excel_dosyasi("Staj başvuruları", _BASLIKLAR, _excel_satirlari(basvurular))
        if adres:
            paket.durum = GonderimPaketi.Durum.KUYRUGA_ALINDI
        paket.dosya.save(f"{uuid4()}.xlsx", ContentFile(excel))
        paket.basvurular.set(basvurular)
        if adres:
            Bildirim.objects.create(
                paket=paket,
                ek_dosya=paket.dosya.name,
                kaynak_durum=Basvuru.Durum.ONAYLANDI,
                hedef_durum=Basvuru.Durum.BUROYA_GONDERILDI,
                alici_eposta=adres,
                konu="Staj başvuruları",
                metin=f"Onaylanmış {len(basvurular)} staj başvurusunun listesi ektedir.",
            )
            _basvurulari_ilerlet(basvurular, request.user)
    return redirect("buro_secim")


@login_required
@never_cache
@require_POST
@transaction.atomic
def elle_isaretle(request: HttpRequest, paket_id: int) -> HttpResponse:
    komisyon_uyesi_gerekli(request.user)
    if settings.BURO_EPOSTA:
        return HttpResponseBadRequest("Büro e-posta adresi ayarlanmış.")
    paket = get_object_or_404(
        GonderimPaketi.objects.select_for_update(), pk=paket_id, tur=GonderimPaketi.Tur.BURO
    )
    if paket.durum != GonderimPaketi.Durum.HAZIR:
        return HttpResponse("Bu paket daha önce gönderilmiş.", status=409)
    if not paket.erisim_kayitlari.filter(kullanici=request.user).exists():
        return _buro_sayfasi(request, "Önce bu paketin Excel dosyasını indirin.", durum_kodu=400)
    basvurular = list(paket.basvurular.select_for_update().order_by("pk"))
    if not basvurular or any(b.durum != Basvuru.Durum.ONAYLANDI for b in basvurular):
        return _buro_sayfasi(
            request, "Paketteki başvuruların hepsi onaylanmış olmalıdır.", durum_kodu=409
        )
    # Ö4: paketlemeden sonra durumu değişen (iptal/değişiklik, yeniden onay) başvurunun
    # Excel'deki bilgisi eskidir; bu paket gönderildi sayılmaz.
    if any(
        b.history.filter(
            history_date__gt=paket.olusturma, history_change_reason__isnull=False
        ).exists()
        for b in basvurular
    ):
        return _buro_sayfasi(
            request, "Paketlemeden sonra değişen başvuru var; yeni paket oluşturun.",
            durum_kodu=409,
        )
    _basvurulari_ilerlet(basvurular, request.user)
    paket.durum = GonderimPaketi.Durum.ELLE_GONDERILDI
    paket.save(update_fields=["durum"])
    return redirect("buro_secim")
