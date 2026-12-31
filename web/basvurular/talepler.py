"""W-39 (K-38): geri çekme, değişiklik/iptal talebi, sağlık raporu ve eski Staj I günü."""

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe
from django_fsm import can_proceed

from .belgeler import belge_islemi, belge_kaydet
from .bildirimler import buro_adresi_izinli, buro_degisiklik_bildirimi, talep_bildirimi
from .forms import EskiStajFormu, RaporFormu, TalepFormu, TalepKararFormu
from .komisyon import komisyon_uyesi_gerekli
from .models import STAJ_BURO_EPOSTA, Basvuru, Belge, Bildirim, DenetimIsi, Talep
from .ogrenci_masa import DEGISIKLIK_NOTU
from .views import _belgeleri_dusur, _ogrenci_basvurulari

# Büro listesine girmiş başvurular: iptal ya da değişiklik büroya da bildirilir (Ö4).
BURO_SONRASI = (
    Basvuru.Durum.BUROYA_GONDERILDI, Basvuru.Durum.KABUL_BELGESI_YUKLENDI, Basvuru.Durum.STAJDA,
)


@login_required
@require_POST
def geri_cek(request: HttpRequest, basvuru_id: int) -> HttpResponse:
    with transaction.atomic():
        basvuru = get_object_or_404(
            _ogrenci_basvurulari(request.user).select_for_update(), pk=basvuru_id
        )
        if not can_proceed(basvuru.geri_cek):
            raise PermissionDenied("Komisyon incelemeye aldıktan sonra geri çekilemez.")
        basvuru.geri_cek(request.user)
        basvuru.save(update_fields=["durum"])
        # Henüz gitmemiş "inceleme bekliyor" e-postası komisyona boşuna gitmesin.
        Bildirim.objects.filter(
            basvuru=basvuru, komisyon_bildirimi=True, durum=Bildirim.Durum.BEKLIYOR
        ).update(durum=Bildirim.Durum.IPTAL)
    return redirect("basvuru_ayrinti", basvuru_id=basvuru.pk)


def _acik(basvuru: Basvuru, rapor: bool) -> bool:
    acik = basvuru.talepler.filter(durum=Talep.Durum.BEKLIYOR)
    raporlar = acik.filter(tur=Talep.Tur.RAPOR)
    return (raporlar if rapor else acik.exclude(tur=Talep.Tur.RAPOR)).exists()


@login_required
@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def talep_ac(request: HttpRequest, basvuru_id: int, rapor: bool = False) -> HttpResponse:
    yaz = request.method == "POST"
    belge = Belge(
        yukleyen=request.user, tur=Belge.Tur.SAGLIK_RAPORU if rapor else Belge.Tur.TALEP_BELGESI
    )
    with belge_islemi(belge):
        basvurular = _ogrenci_basvurulari(request.user)
        basvuru = get_object_or_404(
            basvurular.select_for_update() if yaz else basvurular, pk=basvuru_id
        )
        izinli = (
            basvuru.durum == Basvuru.Durum.STAJDA if rapor
            else basvuru.durum in Basvuru.TALEP_DURUMLARI
        )
        if not izinli or _acik(basvuru, rapor):
            raise PermissionDenied("Bu başvuruda şu an talep açılamaz.")
        veri = (request.POST, request.FILES) if yaz else (None, None)
        form = RaporFormu(*veri, basvuru=basvuru) if rapor else TalepFormu(*veri)
        if yaz and form.is_valid():
            alanlar = form.cleaned_data
            if dosya := alanlar.get("dosya"):
                belge.basvuru = basvuru
                belge_kaydet(belge, dosya)
            talep = Talep(
                basvuru=basvuru,
                tur=Talep.Tur.RAPOR if rapor else alanlar["tur"],
                gerekce=alanlar.get("gerekce", ""),
                rapor_baslangic=alanlar.get("rapor_baslangic"),
                rapor_bitis=alanlar.get("rapor_bitis"),
                belge=belge if dosya else None,
            )
            talep.save()
            talep_bildirimi(talep)
            return redirect("basvuru_ayrinti", basvuru_id=basvuru.pk)
    return render(
        request,
        "basvurular/talep.html",
        {"basvuru": basvuru, "form": form, "rapor": rapor, "buro": STAJ_BURO_EPOSTA},
        status=400 if form.errors else 200,
    )


def rapor_bildir(request: HttpRequest, basvuru_id: int) -> HttpResponse:
    return talep_ac(request, basvuru_id, rapor=True)


@login_required
@never_cache
@require_safe
def komisyon_talepleri(request: HttpRequest) -> HttpResponse:
    komisyon_uyesi_gerekli(request.user)
    talepler = (
        Talep.objects.filter(durum=Talep.Durum.BEKLIYOR)
        .select_related("basvuru__ogrenci", "basvuru__ek1_formu")
        .defer("basvuru__ek1_formu__tc_kimlik")
        .order_by("olusturma", "pk")
    )
    return render(request, "basvurular/komisyon_talepleri.html", {"talepler": talepler})


@login_required
@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def talep_karar(request: HttpRequest, talep_id: int) -> HttpResponse:
    komisyon_uyesi_gerekli(request.user)
    yaz = request.method == "POST"
    islem = request.POST.get("islem") if yaz else None
    if yaz and islem not in {"kabul", "ret"}:
        return HttpResponseBadRequest("Geçersiz işlem.")
    with transaction.atomic():
        talepler = Talep.objects.select_for_update() if yaz else Talep.objects.all()
        talep = get_object_or_404(talepler, pk=talep_id)
        basvurular = Basvuru.objects.select_for_update() if yaz else Basvuru.objects.all()
        basvuru = basvurular.get(pk=talep.basvuru_id)
        form = TalepKararFormu(request.POST if yaz else None)
        if yaz and talep.durum != Talep.Durum.BEKLIYOR:
            return HttpResponse("Bu talep zaten karara bağlandı.", status=409)
        if yaz and form.is_valid():
            notu = form.cleaned_data["karar_notu"]
            gecis = None
            if islem == "kabul" and talep.tur == Talep.Tur.IPTAL:
                gecis = basvuru.iptal_et
            elif islem == "kabul" and talep.tur != Talep.Tur.RAPOR:
                gecis = basvuru.degisiklik_kabul
                notu = notu or DEGISIKLIK_NOTU
            if gecis and not can_proceed(gecis):
                return HttpResponse("Başvuru bu durumda değiştirilemez.", status=409)
            talep.durum = Talep.Durum.KABUL if islem == "kabul" else Talep.Durum.RET
            talep.karar_notu = form.cleaned_data["karar_notu"]
            talep.karar_veren = request.user
            talep.karar_zamani = timezone.now()
            talep.save()
            if gecis:
                buroda = basvuru.durum in BURO_SONRASI
                # Durum geçişi kendi e-postasını yazar (düzeltme bekliyor / iptal).
                gecis(request.user, not_metni=notu)
                basvuru.save(update_fields=["durum"])
                if talep.tur == Talep.Tur.IPTAL:
                    # İptal edilen başvurunun açık raporu karara kalmaz.
                    basvuru.talepler.filter(durum=Talep.Durum.BEKLIYOR).update(
                        durum=Talep.Durum.RET, karar_veren=request.user,
                        karar_zamani=talep.karar_zamani,
                    )
                else:
                    # Ö1: eski form ve kabul belgesi geçersiz; yeni form imzalatılıp yüklenir.
                    _belgeleri_dusur(
                        basvuru, [DenetimIsi.Tur.EK1_URETIM, DenetimIsi.Tur.EK2_URETIM],
                        [
                            Belge.Tur.EK1_URETILEN, Belge.Tur.EK1_IMZALI, Belge.Tur.EK2_URETILEN,
                            Belge.Tur.EK2_PDF, Belge.Tur.KABUL_BELGESI,
                        ],
                    )
                if buroda:
                    buro_degisiklik_bildirimi(
                        basvuru, talep.get_tur_display(), iptal=talep.tur == Talep.Tur.IPTAL
                    )
            else:
                talep_bildirimi(talep)
            return redirect("komisyon_talepleri")
    return render(
        request,
        "basvurular/talep_karar.html",
        {"talep": talep, "basvuru": basvuru, "ek1": getattr(basvuru, "ek1_formu", None),
         "form": form, "buroda": basvuru.durum in BURO_SONRASI and talep.tur != Talep.Tur.RAPOR,
         "buro_adresi": buro_adresi_izinli(settings.BURO_EPOSTA)},
        status=400 if form.errors else 200,
    )


@login_required
@require_POST
def eski_staj1_gun(request: HttpRequest, basvuru_id: int) -> HttpResponse:
    komisyon_uyesi_gerekli(request.user)
    with transaction.atomic():
        basvuru = get_object_or_404(Basvuru.objects.select_for_update(), pk=basvuru_id)
        if not basvuru.eski_staj1:
            raise Http404
        # K1: aktarılmış gün Excel'e geçti; TAMAMLANDI'da aktarımdan önce düzeltilebilir.
        if basvuru.durum in Basvuru.KAPALI_DURUMLAR - {Basvuru.Durum.TAMAMLANDI}:
            return HttpResponse("Kapanmış başvuru değiştirilemez.", status=409)
        form = EskiStajFormu(request.POST, instance=basvuru)
        if not form.is_valid():
            return HttpResponseBadRequest(" ".join(form.errors.get("eski_staj1_gun", [])))
        form.save()
    return redirect("komisyon_basvuru_ayrinti", basvuru_id=basvuru.pk)
