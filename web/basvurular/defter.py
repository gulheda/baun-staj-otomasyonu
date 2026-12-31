from datetime import timedelta
from hashlib import sha256

from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db import transaction
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe
from pypdfium2 import PdfiumError

from .belgeler import pdf_kucuk_resim, pdf_sayfa_sayisi
from .defter_kontrol import Bulgu, defter_on_kontrol
from .forms import DefterDuzeltmeFormu
from .komisyon import komisyon_uyesi_gerekli
from .models import Basvuru, Belge, BelgeErisimKaydi, DefterSayfaNotu, Kullanici

# Ö7: sonuç defter ve bulguları etkileyen başvuru bilgileri değişmedikçe yeniden hesaplanmaz.
BULGU_ONBELLEK_SURESI = 60 * 60 * 24 * 30


def _bulgu_anahtari(belge: Belge, basvuru: Basvuru) -> str:
    ek1 = getattr(basvuru, "ek1_formu", None)
    imza = (
        belge.pk, belge.sha256, basvuru.baslangic_tarihi, basvuru.bitis_tarihi,
        ek1 and ek1.baslangic, ek1 and ek1.bitis, basvuru.cumartesi_sayilir,
        basvuru.staj_gunleri, basvuru.ogrenci.get_full_name(), basvuru.ogrenci.ogrenci_no,
    )
    return "defter-bulgu:" + sha256(repr(imza).encode()).hexdigest()


def belge_bulgulari(belge: Belge, basvuru: Basvuru) -> list[Bulgu] | None:
    """Kayıtlı defterin ön kontrolü; dosya okunamıyorsa bunu söyleyen tek bulgu."""
    anahtar = _bulgu_anahtari(belge, basvuru)
    if (bulgular := cache.get(anahtar)) is not None:
        return bulgular
    try:
        with belge.dosya.open("rb") as dosya:
            bulgular = defter_on_kontrol(dosya.read(), basvuru)
    except (FileNotFoundError, PdfiumError):
        return [Bulgu(None, "Otomatik kontrol yapılamadı: defter metni okunamadı.")]
    cache.set(anahtar, bulgular, BULGU_ONBELLEK_SURESI)
    return bulgular


def ogrenci_bulgulari(basvuru: Basvuru) -> list[Bulgu] | None:
    """Öğrenciye yalnız yüklediği defter komisyonda beklerken gösterilir."""
    if basvuru.durum != Basvuru.Durum.DEFTER_YUKLENDI:
        return None
    belge = basvuru.belgeler.filter(tur=Belge.Tur.DEFTER, etkin=True).first()
    return belge_bulgulari(belge, basvuru) if belge else None


@login_required
@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def incele(request: HttpRequest, basvuru_id: int) -> HttpResponse:
    komisyon_uyesi_gerekli(request.user)
    yaz = request.method == "POST"
    islem = request.POST.get("islem") if yaz else None
    if yaz and islem not in {"duzeltme_iste", "onayla", "sicil_teslim"}:
        return HttpResponseBadRequest("Geçersiz işlem.")

    with transaction.atomic():
        basvurular = Basvuru.objects.select_for_update() if yaz else Basvuru.objects.all()
        basvuru = get_object_or_404(basvurular, pk=basvuru_id)
        if islem == "sicil_teslim":
            if basvuru.durum != Basvuru.Durum.SICIL_YUKLENDI:
                return HttpResponse("Başvuru sicil fişi aşamasında değil.", status=409)
            basvuru.sicil_fisini_isaretle(request.user)
            basvuru.tamamla(request.user)
            basvuru.save(update_fields=["durum"])
            return redirect("defter_incele", basvuru_id=basvuru.pk)

        belge = basvuru.belgeler.filter(tur=Belge.Tur.DEFTER, etkin=True).first()
        if yaz and (
            basvuru.durum != Basvuru.Durum.DEFTER_YUKLENDI
            or belge is None
            or request.POST.get("belge") != str(belge.pk)
        ):
            return HttpResponse("İnceleme güncellendi. Sayfayı yenileyin.", status=409)

        sayfa_sayisi = 0
        if belge is not None:
            try:
                with belge.dosya.open("rb") as dosya:
                    sayfa_sayisi = pdf_sayfa_sayisi(dosya.read())
            except (FileNotFoundError, PdfiumError):
                pass
        if yaz and not sayfa_sayisi:
            return HttpResponse("Defterin sayfaları açılamadı.", status=409)

        form = None
        if sayfa_sayisi and basvuru.durum == Basvuru.Durum.DEFTER_YUKLENDI:
            if islem == "onayla":
                basvuru.defteri_onayla(request.user)
                basvuru.save(update_fields=["durum"])
                return redirect("defter_incele", basvuru_id=basvuru.pk)
            form = DefterDuzeltmeFormu(
                request.POST if yaz else None, sayfa_sayisi=sayfa_sayisi
            )
            if yaz and form.is_valid():
                notlar = [
                    DefterSayfaNotu(
                        basvuru=basvuru, belge=belge, sayfa_no=no,
                        not_metni=form.cleaned_data[f"not_{no}"], yazan=request.user,
                    )
                    for no in sorted(set(form.cleaned_data["sayfalar"]))
                ]
                DefterSayfaNotu.objects.bulk_create(notlar)
                not_metni = "\n".join(
                    f"Sayfa {not_.sayfa_no}: "
                    f"{' '.join(not_.not_metni.split()) or 'Düzeltme gerekli.'}"
                    for not_ in notlar
                )
                basvuru.defter_duzeltme_iste(request.user, not_metni=not_metni)
                basvuru.save(update_fields=["durum"])
                return redirect("defter_incele", basvuru_id=basvuru.pk)

    return render(
        request,
        "basvurular/defter.html",
        {
            "basvuru": basvuru,
            "belge": belge,
            "bulgular": belge_bulgulari(belge, basvuru) if sayfa_sayisi else None,
            "form": form,
            "sayfalar": form.sayfa_alanlari() if form else [
                (no, None, None) for no in range(1, sayfa_sayisi + 1)
            ],
            "sicil_asamasi": basvuru.durum == Basvuru.Durum.SICIL_YUKLENDI,
        },
        status=400 if yaz else 200,
    )


@never_cache
@require_safe
def sayfa_resmi(request: HttpRequest, belge_id: int, sayfa_no: int) -> HttpResponse:
    kullanici = request.user
    if not isinstance(kullanici, Kullanici) or not kullanici.is_active:
        raise Http404
    defterler = Belge.objects.filter(tur=Belge.Tur.DEFTER)
    if kullanici.rol == Kullanici.Rol.OGRENCI:
        defterler = defterler.filter(basvuru__ogrenci=kullanici)
    elif kullanici.rol != Kullanici.Rol.KOMISYON:
        raise Http404
    belge = get_object_or_404(defterler, pk=belge_id)
    try:
        with belge.dosya.open("rb") as dosya:
            png = pdf_kucuk_resim(dosya.read(), sayfa_no)
    except (FileNotFoundError, IndexError, PdfiumError) as hata:
        raise Http404 from hata
    # K11: defter açılışı 200 küçük resim ister; erişim kişi başına 10 dakikada bir yazılır.
    yakin = timezone.now() - timedelta(minutes=10)
    if request.method == "GET" and not BelgeErisimKaydi.objects.filter(
        belge=belge, kullanici=kullanici, erisim_zamani__gte=yakin
    ).exists():
        BelgeErisimKaydi.objects.create(belge=belge, kullanici=kullanici)
    return HttpResponse(png, content_type="image/png")
