from datetime import date
from io import BytesIO
from uuid import uuid4

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.files.base import ContentFile
from django.db import transaction
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font

from staj_denetim.takvim import is_gunleri

from .belgeler import belge_islemi
from .bildirimler import buro_adresi_izinli
from .forms import BuroFiltreFormu, BuroSecimFormu
from .models import Basvuru, Bildirim, GonderimPaketi, Kullanici

_BASLIKLAR = (
    "Sıra", "Öğrenci No", "Ad Soyad", "T.C. Kimlik No", "Uyruk", "E-posta", "Telefon",
    "Staj Türü", "Başlangıç", "Bitiş", "İş Günü", "Firma Adı", "Firma Telefonu",
    "Firma E-postası", "Yetkili Ad Soyad", "Yetkili Unvan", "Cumartesi", "Ücret", "Yurt Dışı",
)


def _komisyon_yetkisi(kullanici: Kullanici) -> None:
    if not kullanici.is_active or kullanici.rol != Kullanici.Rol.KOMISYON:
        raise PermissionDenied


def _tarih(tarih: date | None) -> str | None:
    return tarih.strftime("%d.%m.%Y") if tarih else None


def _ek1_kimlik_numarasi(basvuru: Basvuru) -> str:
    ek1 = getattr(basvuru, "ek1_formu", None)
    if ek1 is None:
        return ""
    numara, _, _ = ek1.tc_kimlik.partition("/")
    return ILLEGAL_CHARACTERS_RE.sub("", numara).strip()


def _excel_olustur(basvurular: list[Basvuru]) -> bytes:
    kitap = Workbook()
    sayfa = kitap.active
    sayfa.title = "Staj başvuruları"
    sayfa.freeze_panes = "A2"
    sayfa.append(_BASLIKLAR)
    for hucre in sayfa[1]:
        hucre.font = Font(bold=True)

    for sira, basvuru in enumerate(basvurular, start=1):
        ek1 = basvuru.ek1_formu
        ogrenci = basvuru.ogrenci
        ilk = ek1.baslangic or basvuru.baslangic_tarihi
        son = ek1.bitis or basvuru.bitis_tarihi
        # K-07: Cumartesi onayı kaydedilene kadar cumartesi iş günü sayılmaz.
        gun_sayisi = len(is_gunleri(ilk, son, cumartesi_sayilir=False)) if ilk and son else None
        satir = (
            sira,
            ek1.ogrenci_no or ogrenci.ogrenci_no,
            ek1.ad_soyad or ogrenci.get_full_name(),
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
        sayfa.append([
            ILLEGAL_CHARACTERS_RE.sub("", deger) if isinstance(deger, str) else deger
            for deger in satir
        ])
        # Form değerlerini formül veya Excel hata türü olarak yorumlama.
        for hucre in sayfa[sira + 1]:
            if isinstance(hucre.value, str):
                hucre.data_type = "s"

    with BytesIO() as dosya:
        kitap.save(dosya)
        return dosya.getvalue()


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
            "paketler": GonderimPaketi.objects.select_related("bildirim"),
            "buro_eposta": settings.BURO_EPOSTA,
            "hata": hata,
        },
        status=durum_kodu,
    )


@login_required
@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def secim(request: HttpRequest) -> HttpResponse:
    _komisyon_yetkisi(request.user)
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
        excel = _excel_olustur(basvurular)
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
    _komisyon_yetkisi(request.user)
    if settings.BURO_EPOSTA:
        return HttpResponseBadRequest("Büro e-posta adresi ayarlanmış.")
    paket = get_object_or_404(GonderimPaketi.objects.select_for_update(), pk=paket_id)
    if paket.durum != GonderimPaketi.Durum.HAZIR:
        return HttpResponse("Bu paket daha önce gönderilmiş.", status=409)
    if not paket.erisim_kayitlari.filter(kullanici=request.user).exists():
        return _buro_sayfasi(request, "Önce bu paketin Excel dosyasını indirin.", durum_kodu=400)
    basvurular = list(paket.basvurular.select_for_update().order_by("pk"))
    if not basvurular or any(b.durum != Basvuru.Durum.ONAYLANDI for b in basvurular):
        return _buro_sayfasi(
            request, "Paketteki başvuruların hepsi onaylanmış olmalıdır.", durum_kodu=409
        )
    _basvurulari_ilerlet(basvurular, request.user)
    paket.durum = GonderimPaketi.Durum.ELLE_GONDERILDI
    paket.save(update_fields=["durum"])
    return redirect("buro_secim")
