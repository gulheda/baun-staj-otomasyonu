from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, F, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce, Concat
from django.forms import model_to_dict
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from staj_denetim.sonuc import Karar

from .forms import HocaKontrolFormu, KomisyonFiltreFormu
from .models import Basvuru, Belge, DenetimSonucu, HocaKontrolu, Itiraz, Kullanici, MaddeSonucu

_KOMISYON_ROLLERI = {Kullanici.Rol.KOMISYON, Kullanici.Rol.YONETICI}
_OZET_DURUMLARI = (
    Basvuru.Durum.INCELEMEDE,
    Basvuru.Durum.DUZELTME_BEKLIYOR,
    Basvuru.Durum.ONAYLANDI,
    Basvuru.Durum.STAJDA,
    Basvuru.Durum.DEFTER_YUKLENDI,
    Basvuru.Durum.TAMAMLANDI,
)


def _erisim_yetkisi(kullanici: Kullanici) -> None:
    if not kullanici.is_active or kullanici.rol not in _KOMISYON_ROLLERI:
        raise PermissionDenied


def komisyon_uyesi_gerekli(kullanici: Kullanici) -> None:
    if not kullanici.is_active or kullanici.rol != Kullanici.Rol.KOMISYON:
        raise PermissionDenied


@login_required
@never_cache
@require_safe
def liste(request: HttpRequest) -> HttpResponse:
    _erisim_yetkisi(request.user)
    filtre = KomisyonFiltreFormu({"durum": Basvuru.Durum.INCELEMEDE, **request.GET.dict()})
    gonderim = Basvuru.history.model.objects.filter(
        id=OuterRef("pk"),
        history_change_reason__in=("TASLAK → ON_KONTROLDE", "DUZELTME_BEKLIYOR → ON_KONTROLDE"),
    ).values("history_date")[:1]
    basvurular = (
        Basvuru.objects.select_related("ogrenci", "ek1_formu")
        .defer("ek1_formu__tc_kimlik")
        .annotate(gonderim_zamani=Coalesce("aydinlatma_okuma_zamani", Subquery(gonderim)))
    )
    if filtre.is_valid():
        alanlar = filtre.cleaned_data
        if alanlar["durum"]:
            basvurular = basvurular.filter(durum=alanlar["durum"])
        if alanlar["staj_turu"]:
            basvurular = basvurular.filter(staj_turu=alanlar["staj_turu"])
        if alanlar["gonderim_tarihi"]:
            basvurular = basvurular.filter(gonderim_zamani__date=alanlar["gonderim_tarihi"])
        if arama := " ".join(alanlar["arama"].split()):
            basvurular = basvurular.alias(
                ogrenci_adi=Concat("ogrenci__first_name", Value(" "), "ogrenci__last_name")
            ).filter(
                Q(ogrenci_adi__icontains=arama)
                | Q(ogrenci__ogrenci_no__icontains=arama)
                | Q(ek1_formu__ad_soyad__icontains=arama)
                | Q(ek1_formu__ogrenci_no__icontains=arama)
            )
        zaman = F("gonderim_zamani")
        tarih_sirasi = (
            zaman.asc(nulls_last=True)
            if alanlar["siralama"] == "eski"
            else zaman.desc(nulls_last=True)
        )
        basvurular = basvurular.order_by(tarih_sirasi, "-olusturma", "-pk")
    else:
        basvurular = basvurular.none()
    return render(
        request,
        "basvurular/komisyon_liste.html",
        {"filtre": filtre, "basvurular": basvurular, "ozet": _durum_ozeti(filtre)},
    )


def _durum_ozeti(filtre: KomisyonFiltreFormu) -> list[dict[str, object]]:
    """Liste üstündeki rakam şeridi: durum başına gerçek başvuru sayısı."""
    sayilar = dict(
        Basvuru.objects.filter(durum__in=_OZET_DURUMLARI)
        .values_list("durum")
        .annotate(sayi=Count("pk"))
    )
    secili = filtre.data.get("durum")
    return [
        {
            "durum": durum,
            "etiket": durum.label,
            "sayi": sayilar.get(durum, 0),
            "secili": secili == durum,
        }
        for durum in _OZET_DURUMLARI
    ]


def _madde_kararlarini_kaydet(kontrol: HocaKontrolu, sonuc: DenetimSonucu | None) -> None:
    if sonuc is None:
        return
    kararlar = {no: getattr(kontrol, alan) for alan, no in kontrol.MADDELER.items() if no}
    yapan = kontrol.yapan
    gerekce = f"Komisyon üyesi kontrolü: {yapan.get_full_name() or yapan.email}"
    if kontrol.not_metni:
        gerekce = f"{gerekce}\n{kontrol.not_metni}"
    secim_kararlari = {
        HocaKontrolu.Secim.UYGUN: Karar.DOGRU,
        HocaKontrolu.Secim.UYGUN_DEGIL: Karar.YANLIS,
        "": Karar.BELIRSIZ,
    }
    for madde in sonuc.maddeler.select_for_update().filter(madde__in=kararlar):
        secim = kararlar[madde.madde]
        if not secim and madde.karar_turu != MaddeSonucu.KararTuru.HOCA:
            continue
        if not madde.history.exists():
            # Toplu oluşturulmuş ön kontrol sonucunun ilk değerini sakla.
            madde._history_user = None
            MaddeSonucu.history.bulk_history_create([madde], default_date=sonuc.olusturma)
        madde.karar = secim_kararlari[secim]
        madde.karar_turu = MaddeSonucu.KararTuru.HOCA
        madde.gerekce = gerekce
        madde.kanit = {"hoca_kontrolu_id": kontrol.pk}
        madde._history_user = yapan
        madde.save(update_fields=["karar", "karar_turu", "gerekce", "kanit"])


@login_required
@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def ayrinti(request: HttpRequest, basvuru_id: int) -> HttpResponse:
    _erisim_yetkisi(request.user)
    yaz = request.method == "POST"
    karar_yetkisi = request.user.rol == Kullanici.Rol.KOMISYON
    if yaz and not karar_yetkisi:
        raise PermissionDenied
    islem = request.POST.get("islem", "") if yaz else ""
    if yaz and islem not in {"kaydet", "onayla", "duzeltme_iste"}:
        return HttpResponseBadRequest("Geçersiz işlem.")

    with transaction.atomic():
        basvurular = Basvuru.objects.select_for_update() if yaz else Basvuru.objects.all()
        basvuru = get_object_or_404(basvurular, pk=basvuru_id)
        belgeler = {belge.tur: belge for belge in basvuru.belgeler.filter(etkin=True)}
        imzali = belgeler.get(Belge.Tur.EK1_IMZALI)
        uretilen = belgeler.get(Belge.Tur.EK1_URETILEN)
        nusha = imzali or belgeler.get(Belge.Tur.EK1_PDF)
        sonuc = nusha.denetimsonucu_set.order_by("-pk").first() if nusha else None
        eksik_belgeler = [
            tur.label
            for tur in (Belge.Tur.EK1_IMZALI, Belge.Tur.EK1_URETILEN)
            if tur not in belgeler
        ]
        inceleme_id = basvuru.guncel_inceleme_id()
        guncel, onceki_not = basvuru.hoca_kontrolu_ve_onceki_not(inceleme_id)
        karar_verilebilir = karar_yetkisi and basvuru.durum == Basvuru.Durum.INCELEMEDE
        form = None
        durum_kodu = 200
        if yaz and (not karar_verilebilir or inceleme_id is None):
            return HttpResponse("Başvuru şu anda incelemede değil.", status=409)
        if karar_verilebilir and inceleme_id is not None:
            surum = (
                f"{inceleme_id}:{imzali.pk if imzali else 0}:"
                f"{uretilen.pk if uretilen else 0}:{guncel.pk if guncel else 0}"
            )
            ilk = model_to_dict(guncel, fields=HocaKontrolFormu.Meta.fields) if guncel else {}
            engellendi = yaz and bool(eksik_belgeler) and islem != "duzeltme_iste"
            form = HocaKontrolFormu(
                request.POST if yaz and not engellendi else None,
                initial={**ilk, "surum": surum},
                islem=islem,
                belgeler_tam=not eksik_belgeler,
            )
            if engellendi:
                durum_kodu = 409
            elif yaz and form.is_valid():
                if form.cleaned_data["surum"] != surum:
                    return HttpResponse(
                        "İnceleme güncellendi. Sayfayı yenileyip kontrolleri tekrar inceleyin.",
                        status=409,
                    )
                kontrol = form.save(commit=False)
                kontrol.basvuru = basvuru
                kontrol.inceleme_id = inceleme_id
                kontrol.yapan = request.user
                if islem == "duzeltme_iste":
                    kontrol.duzeltme_notu = kontrol.duzeltme_metni(
                        form.cleaned_data["duzeltme_notu"]
                    )
                kontrol.save()
                if not eksik_belgeler:
                    _madde_kararlarini_kaydet(kontrol, sonuc)
                if islem == "onayla":
                    basvuru.onayla(request.user)
                    basvuru.save(update_fields=["durum"])
                elif islem == "duzeltme_iste":
                    basvuru.duzeltme_iste(request.user, not_metni=kontrol.duzeltme_notu)
                    basvuru.save(update_fields=["durum"])
                return redirect("komisyon_basvuru_ayrinti", basvuru_id=basvuru.pk)
            elif yaz:
                durum_kodu = 400

    maddeler = ()
    if sonuc:
        maddeler = sonuc.maddeler.all()
        if guncel is None:
            maddeler = maddeler.exclude(karar_turu=MaddeSonucu.KararTuru.HOCA)
    return render(
        request,
        "basvurular/komisyon_ayrinti.html",
        {
            "basvuru": basvuru,
            "ek1": getattr(basvuru, "ek1_formu", None),
            "nusha": nusha,
            "uretilen": uretilen,
            "eksik_belgeler": eksik_belgeler,
            "maddeler": maddeler,
            "gecmis": basvuru.history.filter(
                Q(history_type="+") | Q(history_change_reason__isnull=False)
            ).select_related("history_user"),
            "itirazlar": Itiraz.objects.filter(madde_sonucu__sonuc__belge__basvuru=basvuru)
            .select_related("madde_sonucu")
            .order_by("-olusturma", "-pk"),
            "form": form,
            "guncel_kontrol": guncel,
            "onceki_duzeltme_notu": onceki_not,
            "defter_incelenebilir": karar_yetkisi and basvuru.durum in {
                Basvuru.Durum.DEFTER_YUKLENDI, Basvuru.Durum.DEFTER_DUZELTME,
                Basvuru.Durum.SICIL_YUKLENDI, Basvuru.Durum.TAMAMLANDI, Basvuru.Durum.AKTARILDI,
            },
        },
        status=durum_kodu,
    )
