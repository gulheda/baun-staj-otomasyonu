from calendar import monthrange
from collections import Counter
from datetime import date, timedelta

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, F, OuterRef, Q, QuerySet, Subquery, Value
from django.db.models.functions import Coalesce, Concat
from django.forms import model_to_dict
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe
from django_fsm import can_proceed

from staj_denetim.sonuc import Karar
from staj_denetim.takvim import takvim_son_gunu

from .bildirimler import buro_degisiklik_bildirimi
from .ek2 import ek2_eksigi
from .forms import EskiStajFormu, HocaKontrolFormu, KapatmaFormu, KomisyonFiltreFormu
from .models import (
    EK2_ENGELLER,
    Basvuru,
    Belge,
    DenetimIsi,
    DenetimSonucu,
    HocaKontrolu,
    Itiraz,
    Kullanici,
    MaddeSonucu,
    Talep,
)
from .templatetags.arayuz import is_gunu, staj_gunleri_metni

_KOMISYON_ROLLERI = {Kullanici.Rol.KOMISYON, Kullanici.Rol.YONETICI}
_OZET_DURUMLARI = (
    Basvuru.Durum.INCELEMEDE,
    Basvuru.Durum.DUZELTME_BEKLIYOR,
    Basvuru.Durum.ONAYLANDI,
    Basvuru.Durum.STAJDA,
    Basvuru.Durum.DEFTER_YUKLENDI,
    Basvuru.Durum.TAMAMLANDI,
)
_TAKVIM_DURUMLARI = (
    Basvuru.Durum.ONAYLANDI,
    Basvuru.Durum.BUROYA_GONDERILDI,
    Basvuru.Durum.KABUL_BELGESI_YUKLENDI,
    Basvuru.Durum.STAJDA,
)
TAKVIM_SINIRI = 12
TAKVIM_UYARI = timedelta(days=90)
MASA_KAGIT_SINIRI = 8
# Görünüm kararı (kural değil): yakın geçmişte bitmiş ve bir yıl içinde başlayacak stajlar.
TAKVIM_GECMIS = timedelta(days=60)
TAKVIM_GELECEK = timedelta(days=365)
_AYLAR = (
    "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
    "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
)


def _erisim_yetkisi(kullanici: Kullanici) -> None:
    if not kullanici.is_active or kullanici.rol not in _KOMISYON_ROLLERI:
        raise PermissionDenied


def komisyon_uyesi_gerekli(kullanici: Kullanici) -> None:
    if not kullanici.is_active or kullanici.rol != Kullanici.Rol.KOMISYON:
        raise PermissionDenied


def _gonderim_zamani() -> Coalesce:
    gonderim = Basvuru.history.model.objects.filter(
        id=OuterRef("pk"),
        history_change_reason__in=("TASLAK → ON_KONTROLDE", "DUZELTME_BEKLIYOR → ON_KONTROLDE"),
    ).values("history_date")[:1]
    return Coalesce("aydinlatma_okuma_zamani", Subquery(gonderim))


def bekleyen_basvurular() -> QuerySet[Basvuru]:
    """İncelemesi komisyon üyesini bekleyenler: İNCELEMEDE olanlar, en eski gönderim önce.

    Başvurular üyeye atanmıyor; her komisyon üyesi hepsini görür ve karar verebilir.
    """
    return (
        Basvuru.objects.filter(durum=Basvuru.Durum.INCELEMEDE)
        .annotate(gonderim_zamani=_gonderim_zamani())
        .order_by(F("gonderim_zamani").asc(nulls_last=True), "olusturma", "pk")
    )


_GUNLER = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")


@login_required
@never_cache
@require_safe
def ana_masa(request: HttpRequest) -> HttpResponse:
    komisyon_uyesi_gerekli(request.user)
    bugun = timezone.localdate()
    bekleyen = bekleyen_basvurular().select_related("ogrenci", "ek1_formu").defer(
        "ek1_formu__tc_kimlik"
    )
    ilk = bekleyen.first()
    sayi = bekleyen.count()
    stajdakiler = Basvuru.objects.filter(durum=Basvuru.Durum.STAJDA).annotate(
        son=Coalesce("ek1_formu__bitis", "bitis_tarihi")
    )
    # Bitiş tarihi geçmiş stajyerden defter beklenir; düzeltme isteneni de yeniden yükleyecek.
    defter_bekleyen = Q(son__lt=bugun)
    rakamlar = stajdakiler.aggregate(
        stajda=Count("pk", filter=~defter_bekleyen | Q(son__isnull=True)),
        defter=Count("pk", filter=defter_bekleyen),
    )
    rakamlar["defter"] += Basvuru.objects.filter(durum=Basvuru.Durum.DEFTER_DUZELTME).count()
    # Görünüm kararı: defter okumaları N'ye girmez, ana cümlenin altında ayrı satırda durur.
    defter_okunacak = Basvuru.objects.filter(durum=Basvuru.Durum.DEFTER_YUKLENDI).count()
    rakamlar["tamam"] = Basvuru.objects.filter(
        durum__in=(Basvuru.Durum.TAMAMLANDI, Basvuru.Durum.AKTARILDI)
    ).count()
    return render(
        request,
        "basvurular/ana_masa.html",
        {
            "tarih": f"{_GUNLER[bugun.weekday()]}, {bugun.day} {_AYLAR[bugun.month - 1]}",
            "bekleyen_sayisi": sayi,
            "kagit_sayisi": min(sayi, MASA_KAGIT_SINIRI),
            "ilk": ilk,
            "defter_okunacak": defter_okunacak,
            "talep_sayisi": Talep.objects.filter(durum=Talep.Durum.BEKLIYOR).count(),
            "defter_durumu": Basvuru.Durum.DEFTER_YUKLENDI,
            "rakamlar": rakamlar,
            "ust_kagit": _ust_kagit(ilk) if ilk else None,
            # K7: takvim biterken komisyon önceden bilsin (sonrası için EK-1 denetlenemez).
            "takvim_sonu": son if (son := takvim_son_gunu()) < bugun + TAKVIM_UYARI else None,
        },
    )


def _ust_kagit(basvuru: Basvuru) -> dict[str, str]:
    """Masadaki en üst kâğıdın dokusu: formun temel alanları (T.C./telefon yok)."""
    ek1 = getattr(basvuru, "ek1_formu", None)
    bas = (ek1 and ek1.baslangic) or basvuru.baslangic_tarihi
    bit = (ek1 and ek1.bitis) or basvuru.bitis_tarihi
    return {
        "ad": basvuru.ogrenci_adi,
        "no": basvuru.ogrenci_numarasi,
        "tur": basvuru.get_staj_turu_display(),
        "firma": (ek1 and ek1.firma_adi) or basvuru.firma_adi,
        "alan": ek1.faaliyet_alani if ek1 else "",
        "yetkili": " · ".join(filter(None, (ek1.yetkili_ad_soyad, ek1.yetkili_unvan)))
        if ek1
        else "",
        "bas": _tarih(bas),
        "bit": _tarih(bit),
        "gun": str(is_gunu(basvuru)),
        "cumartesi": ek1.cumartesi if ek1 else "",
        "ek": basvuru.form_adi,
        "gunler": staj_gunleri_metni(basvuru),
    }


def _tarih(gun: date | None) -> str:
    return gun.strftime("%d.%m.%Y") if gun else "—"


def _sira(basvuru: Basvuru) -> dict[str, object] | None:
    """İnceleme ekranındaki k / N sayacı: bekleyenler arasında bu başvurunun yeri."""
    kimlikler = list(bekleyen_basvurular().values_list("pk", flat=True))
    if basvuru.pk not in kimlikler:
        # Karar verilip incelemeden çıkan başvurudan sıradakine geçilebilsin.
        return {"sonraki_bekleyen": kimlikler[0]} if kimlikler else None
    i = kimlikler.index(basvuru.pk)
    return {
        "k": i + 1,
        "n": len(kimlikler),
        "onceki": kimlikler[i - 1] if i else None,
        "sonraki": kimlikler[i + 1] if i + 1 < len(kimlikler) else None,
    }


@login_required
@never_cache
@require_safe
def liste(request: HttpRequest) -> HttpResponse:
    _erisim_yetkisi(request.user)
    filtre = KomisyonFiltreFormu({"durum": Basvuru.Durum.INCELEMEDE, **request.GET.dict()})
    basvurular = (
        Basvuru.objects.select_related("ogrenci", "ek1_formu")
        .defer("ek1_formu__tc_kimlik")
        .annotate(gonderim_zamani=_gonderim_zamani())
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
        {
            "filtre": filtre,
            "basvurular": basvurular,
            "ozet": _durum_ozeti(filtre),
            # Süzgeçte açıkça seçilen durum takvimi de süzer; varsayılan görünüm genel takvimdir.
            "takvim": staj_takvimi(
                timezone.localdate(),
                filtre.cleaned_data["durum"] if filtre.is_valid() and "durum" in request.GET
                else None,
            ),
        },
    )


def _durum_ozeti(filtre: KomisyonFiltreFormu) -> list[dict[str, object]]:
    """Liste üstündeki rakam şeridi: durum başına gerçek başvuru sayısı."""
    sayilar = dict(
        Basvuru.objects.filter(durum__in=_OZET_DURUMLARI)
        .values_list("durum")
        .annotate(sayi=Count("pk"))
    )
    secili = filtre.data.get("durum")
    # K10: pay, taslak dışındaki bütün başvurulara göre (şeritte olmayan durumlar da sayılır).
    toplam = Basvuru.objects.exclude(durum=Basvuru.Durum.TASLAK).count()
    return [
        {
            "durum": durum,
            "etiket": durum.label,
            "sayi": sayilar.get(durum, 0),
            "secili": secili == durum,
            # SVG öznitelikleri için noktalı yüzde (yerel biçim virgül basar).
            "pay": f"{sayilar.get(durum, 0) / toplam * 100:.1f}" if toplam else "0",
        }
        for durum in _OZET_DURUMLARI
    ]


def _yuzde(deger: float) -> str:
    return f"{max(0.0, min(deger, 1.0)) * 100:.3f}"


def _aralik(bas: date, bitis: date) -> str:
    ilk, son = _AYLAR[bas.month - 1], _AYLAR[bitis.month - 1]
    if bas.year != bitis.year:
        return f"{ilk} {bas.year} – {son} {bitis.year}"
    return f"{ilk} – {son} {bitis.year}" if ilk != son else f"{son} {bitis.year}"


def staj_takvimi(bugun: date, durum: str | None = None) -> dict[str, object]:
    """Liste üstündeki Gantt: tarihli, onaylanmış ve stajdaki başvurular; en çok 12 satır.

    `durum` verilirse yalnız o durumdaki tarihli başvurular çizilir (listeyle tutarlı).
    """
    durumlar = (durum,) if durum else _TAKVIM_DURUMLARI
    kayitlar = (
        Basvuru.objects.filter(durum__in=durumlar)
        .annotate(
            ilk=Coalesce("ek1_formu__baslangic", "baslangic_tarihi"),
            son=Coalesce("ek1_formu__bitis", "bitis_tarihi"),
        )
        .filter(ilk__isnull=False, son__gte=F("ilk"))
        .filter(
            son__gte=bugun - TAKVIM_GECMIS,
            ilk__lte=bugun + TAKVIM_GELECEK,
            # Yazım hatalı uç yıllar (ör. 0026, 9999) ekseni bozmasın, ay sayacı taşmasın.
            ilk__gte=bugun - 2 * TAKVIM_GELECEK,
            son__lte=bugun + 2 * TAKVIM_GELECEK,
        )
        .select_related("ogrenci", "ek1_formu")
        .defer("ek1_formu__tc_kimlik")
        .order_by("ilk", "son", "pk")
    )
    toplam = kayitlar.count()
    secilen = list(kayitlar[:TAKVIM_SINIRI])
    if not secilen:
        return {"satirlar": [], "toplam": 0, "fazla": 0, "suzulu": bool(durum)}
    bas = min(k.ilk for k in secilen).replace(day=1)
    en_son = max(k.son for k in secilen)
    bitis = en_son.replace(day=monthrange(en_son.year, en_son.month)[1])
    gun = (bitis - bas).days + 1

    aylar, ay = [], bas
    while ay <= bitis:
        aylar.append({"ad": _AYLAR[ay.month - 1], "x": _yuzde((ay - bas).days / gun)})
        ay = date(ay.year + ay.month // 12, ay.month % 12 + 1, 1)

    # "+n başvuru daha" çizelgeye sığmayanların en sık durumuyla süzülmüş listeyi açar.
    fazla_durumlar = Counter(kayitlar[TAKVIM_SINIRI:].values_list("durum", flat=True))
    satirlar = []
    for sira, k in enumerate(secilen):
        ek1 = getattr(k, "ek1_formu", None)
        sure = (k.son - k.ilk).days + 1
        satirlar.append({
            "basvuru": k,
            "ad": k.ogrenci_adi or "—",
            "firma": (ek1 and ek1.firma_adi) or k.firma_adi or "—",
            "ilk": k.ilk,
            "son": k.son,
            "x": _yuzde((k.ilk - bas).days / gun),
            "genislik": _yuzde(sure / gun),
            "gecen": _yuzde((bugun - k.ilk).days / sure),
            "y": 24 + sira * 36,
        })
    bugun_icinde = bas <= bugun <= bitis
    bugun_x = (bugun - bas).days / gun + 0.5 / gun
    return {
        "satirlar": satirlar,
        "toplam": toplam,
        "fazla": toplam - len(secilen),
        "fazla_durum": max(
            durumlar, key=lambda d: fazla_durumlar[d]
        ) if fazla_durumlar else "",
        "aylar": aylar,
        "aralik": _aralik(bas, bitis),
        "yukseklik": 24 + len(satirlar) * 36 + 24,
        "izgara_alt": 24 + len(satirlar) * 36,
        "bugun": {
            "x": _yuzde(bugun_x),
            "etiket": f"Bugün · {bugun.day} {_AYLAR[bugun.month - 1][:3]}",
            "sona_yakin": bugun_x > 0.78,
        } if bugun_icinde else None,
    }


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


@transaction.atomic
def _kapat(request: HttpRequest, basvuru_id: int) -> HttpResponse:
    basvuru = get_object_or_404(Basvuru.objects.select_for_update(), pk=basvuru_id)
    if not can_proceed(basvuru.komisyon_kapat):
        return HttpResponse("Başvuru bu durumda kapatılamaz.", status=409)
    form = KapatmaFormu(request.POST)
    if not form.is_valid():
        return HttpResponseBadRequest("Kapatma gerekçesini yazın.")
    # Büroya gitmiş başvuru (değişiklikle düzeltmeye dönen ya da defteri düzeltmede) kapanınca
    # büro da öğrenir (Ö4).
    defterde = basvuru.durum == Basvuru.Durum.DEFTER_DUZELTME
    buroda = basvuru.durum in {
        Basvuru.Durum.DUZELTME_BEKLIYOR, Basvuru.Durum.DEFTER_DUZELTME
    } and basvuru.history.filter(durum=Basvuru.Durum.BUROYA_GONDERILDI).exists()
    basvuru.komisyon_kapat(request.user, not_metni=form.cleaned_data["gerekce"])
    basvuru.save(update_fields=["durum", "ret_gerekcesi"])
    basvuru.talepler.filter(durum=Talep.Durum.BEKLIYOR).update(
        durum=Talep.Durum.RET, karar_veren=request.user, karar_zamani=timezone.now()
    )
    # Kapalı başvuruya sonradan EK-1/EK-2 üretilmesin.
    DenetimIsi.objects.filter(
        basvuru=basvuru, tur__in=[DenetimIsi.Tur.EK1_URETIM, DenetimIsi.Tur.EK2_URETIM]
    ).exclude(durum=DenetimIsi.Durum.BITTI).update(
        durum=DenetimIsi.Durum.IPTAL, alinma_zamani=None, guncelleme=timezone.now()
    )
    if buroda:
        buro_degisiklik_bildirimi(
            basvuru, Talep.Tur.IPTAL.label, iptal=True, staj_yapildi=defterde
        )
    return redirect("komisyon_basvuru_ayrinti", basvuru_id=basvuru.pk)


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
    if yaz and islem not in {"kaydet", "onayla", "duzeltme_iste", "reddet", "kapat"}:
        return HttpResponseBadRequest("Geçersiz işlem.")
    if islem == "kapat":
        return _kapat(request, basvuru_id)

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
        ek2_eksik = ek2_eksigi(basvuru, belgeler)
        if ek2_eksik and EK2_ENGELLER:
            eksik_belgeler.append(ek2_eksik)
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
            engellendi = yaz and bool(eksik_belgeler) and islem not in {"duzeltme_iste", "reddet"}
            form = HocaKontrolFormu(
                request.POST if yaz and not engellendi else None,
                initial={**ilk, "surum": surum},
                islem=islem,
                belgeler_tam=not eksik_belgeler,
                donem=basvuru.donem_staji,
                ek2=basvuru.ek2_gerekli,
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
                elif islem == "reddet":
                    basvuru.reddet(request.user, not_metni=form.cleaned_data["duzeltme_notu"])
                    basvuru.save(update_fields=["durum", "ret_gerekcesi"])
                elif islem == "duzeltme_iste":
                    if any(
                        getattr(kontrol, alan) == HocaKontrolu.Secim.UYGUN_DEGIL
                        for alan in HocaKontrolu.EK2_MADDELERI
                    ):
                        # Reddedilen imzalı EK-2 düşer; aynı dosya yeniden yüklenemez (views).
                        basvuru.belgeler.filter(tur=Belge.Tur.EK2_PDF, etkin=True).update(
                            etkin=False
                        )
                    if any(
                        getattr(kontrol, alan) == HocaKontrolu.Secim.UYGUN_DEGIL
                        for alan in HocaKontrolu.MADDELER
                    ):
                        # K-39 eki: imza/kaşe reddedildiyse form değişmese de yeni nüsha şart.
                        basvuru.belgeler.filter(tur=Belge.Tur.EK1_IMZALI, etkin=True).update(
                            etkin=False
                        )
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
            "ek2_belgeleri": [
                belgeler[tur]
                for tur in (Belge.Tur.EK2_PDF, Belge.Tur.EK2_URETILEN)
                if tur in belgeler  # K-38: yüklenmiş EK-2 gereklilik değişse de görünür
            ],
            "maddeler": maddeler,
            "ders_programi": belgeler.get(Belge.Tur.DERS_PROGRAMI),
            "gecmis": basvuru.history.filter(
                Q(history_type="+") | Q(history_change_reason__isnull=False)
            ).select_related("history_user"),
            "itirazlar": Itiraz.objects.filter(madde_sonucu__sonuc__belge__basvuru=basvuru)
            .select_related("madde_sonucu")
            .order_by("-olusturma", "-pk"),
            "form": form,
            "sira": _sira(basvuru),
            "guncel_kontrol": guncel,
            "onceki_duzeltme_notu": onceki_not,
            "talepler": basvuru.talepler.select_related("belge"),
            "kapatma_formu": KapatmaFormu()
            if karar_yetkisi and basvuru.durum in Basvuru.KAPATILABILIR else None,
            "eski_staj_formu": EskiStajFormu(instance=basvuru)
            if karar_yetkisi and basvuru.eski_staj1
            and basvuru.durum not in Basvuru.KAPALI_DURUMLAR - {Basvuru.Durum.TAMAMLANDI}
            else None,
            "defter_incelenebilir": karar_yetkisi and basvuru.durum in {
                Basvuru.Durum.DEFTER_YUKLENDI, Basvuru.Durum.DEFTER_DUZELTME,
                Basvuru.Durum.SICIL_YUKLENDI, Basvuru.Durum.TAMAMLANDI, Basvuru.Durum.AKTARILDI,
            },
        },
        status=durum_kodu,
    )
