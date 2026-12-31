from hashlib import sha256

from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import AnonymousUser
from django.contrib.auth.views import LoginView
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.db.models import Q, QuerySet
from django.forms import model_to_dict
from django.http import FileResponse, Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from staj_denetim.ek2 import ek2_gerekli

from .belgeler import XLSX_ICERIK_TURU, belge_islemi, belge_kaydet
from .defter import belge_bulgulari, ogrenci_bulgulari
from .denetim import maddeleri_kaydet
from .ek2 import ek2_eksigi
from .forms import (
    BasvuruFormu,
    BelgeFormu,
    DefterYuklemeFormu,
    Ek1GirisFormu,
    Ek2GirisFormu,
    GirisFormu,
    GonderimFormu,
    ItirazFormu,
    KabulBelgesiFormu,
    ModelBasvuruFormu,
    TanitimGirisFormu,
)
from .hesap import COK_DENEME, istemci_ip, say, sayaci_artir, sinirda
from .models import (
    EK2_ENGELLER,
    STAJ_BURO_EPOSTA,
    Basvuru,
    Belge,
    BelgeErisimKaydi,
    DenetimIsi,
    Ek1Formu,
    Ek2Formu,
    GonderimPaketi,
    HocaKontrolu,
    Itiraz,
    Kullanici,
    MaddeSonucu,
    OtomatikIslem,
)
from .ogrenci_masa import ogrenci_masasi

YENI_NUSHA = "Yeni imzalı nüshayı yükleyin."


def _rol_sayfasi(kullanici: Kullanici) -> str:
    if kullanici.rol == Kullanici.Rol.OGRENCI:
        return "basvurularim"
    if kullanici.rol == Kullanici.Rol.KOMISYON:
        return "ana_masa"
    if kullanici.rol == Kullanici.Rol.YONETICI:
        return "komisyon"
    raise PermissionDenied


def _gorulebilen_basvurular(kullanici: Kullanici | AnonymousUser) -> QuerySet[Basvuru]:
    if not isinstance(kullanici, Kullanici) or not kullanici.is_active:
        return Basvuru.objects.none()
    if kullanici.rol == Kullanici.Rol.OGRENCI:
        return Basvuru.objects.filter(ogrenci=kullanici)
    if kullanici.rol in {Kullanici.Rol.KOMISYON, Kullanici.Rol.YONETICI}:
        return Basvuru.objects.all()
    return Basvuru.objects.none()


def _ogrenci_basvurulari(kullanici: Kullanici) -> QuerySet[Basvuru]:
    if kullanici.rol != Kullanici.Rol.OGRENCI or not kullanici.is_active:
        raise PermissionDenied
    return _gorulebilen_basvurular(kullanici)


def _duzenlenebilir_basvuru(kullanici: Kullanici, basvuru_id: int, *, kilitle: bool) -> Basvuru:
    basvurular = _ogrenci_basvurulari(kullanici)
    if kilitle:
        basvurular = basvurular.select_for_update()
    basvuru = get_object_or_404(basvurular, pk=basvuru_id)
    if not basvuru.ogrenci_duzenleyebilir:
        raise PermissionDenied("Bu başvuru öğrenci tarafından değiştirilemez.")
    return basvuru


class GirisView(LoginView):
    template_name = "basvurular/giris.html"
    form_class = GirisFormu

    def get_success_url(self) -> str:
        # K3: e-postadaki bağlantı girişten sonra o sayfayı açar (yalnız bu sitedeki adres).
        return self.get_redirect_url() or reverse(_rol_sayfasi(self.request.user))

    def get_context_data(self, **ek: object) -> dict[str, object]:
        return super().get_context_data(tanitim_formu=TanitimGirisFormu(), **ek)

    def post(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        # W-40: sınır dolunca şifre hiç denetlenmez (doğru şifre de aynı yanıtı alır).
        if sinirda("giris", request, request.POST.get("username", "")):
            return self.render_to_response(
                self.get_context_data(form=self.form_class(request), hata=COK_DENEME), status=429
            )
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form: AuthenticationForm) -> HttpResponse:
        say("giris", self.request, self.request.POST.get("username", ""))
        return super().form_invalid(form)


def tanitim_modu(request: HttpRequest) -> dict[str, bool]:
    return {"DEMO_GIRIS": settings.DEMO_GIRIS}


def _sinir_asildi(request: HttpRequest) -> bool:
    return sayaci_artir(f"tanitim-giris:{istemci_ip(request)}", 60) > 10


def _tanitim_hesabi(ogrenci_no: str) -> Kullanici | None:
    eposta = f"{ogrenci_no}@demo.invalid"
    adaylar = Kullanici.objects.filter(Q(ogrenci_no=ogrenci_no) | Q(email=eposta))
    # Numaraya bağlı tek bir yetkili veya kapalı hesap bile varsa giriş reddedilir.
    if adaylar.exclude(
        rol=Kullanici.Rol.OGRENCI, is_superuser=False, is_active=True
    ).exists():
        return None
    return adaylar.order_by("pk").first() or Kullanici.objects.get_or_create(
        email=eposta, defaults={"ogrenci_no": ogrenci_no, "password": make_password(None)}
    )[0]


def tanitim_giris(request: HttpRequest) -> HttpResponse:
    if not settings.DEMO_GIRIS:
        raise Http404
    if request.method != "POST":
        return redirect("giris")
    sinirda = _sinir_asildi(request)
    form = TanitimGirisFormu(request.POST)
    if sinirda:
        form.add_error(None, "Çok fazla deneme. Bir dakika sonra yeniden deneyin.")
    elif form.is_valid():
        hesap = _tanitim_hesabi(form.cleaned_data["ogrenci_no"])
        if hesap:
            login(request, hesap)
            return redirect("basvurularim")
        form.add_error(None, "Bu numarayla tanıtım girişi yapılamaz.")
    return render(
        request,
        "basvurular/giris.html",
        {"form": GirisFormu(request), "tanitim_formu": form},
        status=429 if sinirda else 400,
    )


@login_required
def anasayfa(request: HttpRequest) -> HttpResponse:
    return redirect(_rol_sayfasi(request.user))


@login_required
def basvurularim(request: HttpRequest) -> HttpResponse:
    basvurular = _ogrenci_basvurulari(request.user)
    # En güncel başvuru masada açık durur; varsa diğerleri altta kart olarak listelenir.
    ilk = basvurular.first()
    masa = None
    if ilk is not None:
        masa = ogrenci_masasi(ilk, ilk.hoca_kontrolu_ve_onceki_not(ilk.guncel_inceleme_id())[0])
    return render(
        request,
        "basvurular/liste.html",
        {
            "baslik": "Başvurularım",
            "basvurular": basvurular,
            "yeni_basvuru": True,
            "basvuru": ilk,
            "masa": masa,
            "defter_bulgulari": ogrenci_bulgulari(ilk) if ilk else None,
            "digerleri": basvurular[1:] if ilk else (),
            "belgeler": ilk.belgeler.filter(etkin=True) if ilk else (),
            "gonderim_formu": GonderimFormu(),
        },
    )


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def basvuru_yeni(request: HttpRequest) -> HttpResponse:
    if _rol_sayfasi(request.user) != "basvurularim":
        raise PermissionDenied
    form_turu = ModelBasvuruFormu if settings.ON_KONTROL_MODEL else BasvuruFormu
    form = form_turu(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        form.instance.ogrenci = request.user
        basvuru = form.save()
        hedef = "basvuru_ayrinti" if settings.ON_KONTROL_MODEL else "ek1_formu"
        return redirect(hedef, basvuru_id=basvuru.pk)
    return render(request, "basvurular/basvuru_formu.html", {"form": form, "basvuru": None})


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def basvuru_duzenle(request: HttpRequest, basvuru_id: int) -> HttpResponse:
    guncelleme = request.method == "POST"
    with transaction.atomic():
        basvuru = _duzenlenebilir_basvuru(request.user, basvuru_id, kilitle=guncelleme)
        form_turu = ModelBasvuruFormu if basvuru.model_akisi else BasvuruFormu
        onceki_form = basvuru.form_adi
        form = form_turu(request.POST if guncelleme else None, instance=basvuru)
        if guncelleme and form.is_valid():
            form.save()
            kayit = getattr(basvuru, "ek1_formu", None)
            # Yaz ↔ dönem geçişi kâğıdı değiştirir (EK-1 / EK-1A): eski belge geçersizleşir.
            if kayit and basvuru.form_adi != onceki_form:
                _form_degisti(basvuru, kayit)
            return redirect("basvuru_ayrinti", basvuru_id=basvuru.pk)
    return render(request, "basvurular/basvuru_formu.html", {"form": form, "basvuru": basvuru})


# EK-1 formunda olup kâğıda basılmayan alan: değişmesi EK-1'i geçersiz kılmaz.
_EK2_SORULARI = {"kamu_kurumu", "devlet_katkisi", "baslangic_gerekcesi"}
_EK2_EKSIK_METNI = {
    "EK-2 formu": "EK-2 formunu doldurup EK-2'yi oluşturun.",
    "İmzalı EK-2": "İmzalı EK-2'yi PDF olarak yükleyin.",
}
DERS_PROGRAMI_EKSIK = "Ders programını (mezunsan transkriptini) PDF olarak yükleyin."
TRANSKRIPT_EKSIK = "Yalnız stajın kaldığını beyan ettin; transkriptini PDF olarak yükle."
_EK1_URETIMI = (DenetimIsi.Tur.EK1_URETIM, Belge.Tur.EK1_URETILEN)
_EK2_URETIMI = (DenetimIsi.Tur.EK2_URETIM, Belge.Tur.EK2_URETILEN)


def _uretim_iste(basvuru: Basvuru, uretim: tuple[str, str] = _EK1_URETIMI) -> None:
    tur, belge_turu = uretim
    isler = DenetimIsi.objects.filter(basvuru=basvuru, tur=tur)
    if basvuru.belgeler.filter(tur=belge_turu, etkin=True).exists():
        return
    if isler.filter(durum__in=[DenetimIsi.Durum.BEKLIYOR, DenetimIsi.Durum.CALISIYOR]).exists():
        return
    isler.filter(durum=DenetimIsi.Durum.HATA).update(durum=DenetimIsi.Durum.IPTAL)
    DenetimIsi.objects.create(basvuru=basvuru, tur=tur)


def _belgeleri_dusur(basvuru: Basvuru, isler: list[str], turler: list[str]) -> None:
    """Form değişince bekleyen üretimi iptal et, eski oluşturulan ve imzalı nüshayı düşür."""
    DenetimIsi.objects.filter(basvuru=basvuru, tur__in=isler).exclude(
        durum=DenetimIsi.Durum.BITTI
    ).update(durum=DenetimIsi.Durum.IPTAL, alinma_zamani=None, guncelleme=timezone.now())
    basvuru.belgeler.filter(tur__in=turler, etkin=True).update(etkin=False)


def _form_degisti(basvuru: Basvuru, kayit: Ek1Formu) -> None:
    # EK-2 öğrenci bilgilerini ve tarihleri EK-1'den alır: o da yeniden oluşturulur.
    _belgeleri_dusur(
        basvuru,
        [DenetimIsi.Tur.EK1_URETIM, DenetimIsi.Tur.EK2_URETIM],
        [
            Belge.Tur.EK1_URETILEN, Belge.Tur.EK1_IMZALI,
            Belge.Tur.EK2_URETILEN, Belge.Tur.EK2_PDF,
        ],
    )
    basvuru.firma_adi = kayit.firma_adi
    basvuru.baslangic_tarihi = kayit.baslangic
    basvuru.bitis_tarihi = kayit.bitis
    basvuru.save(update_fields=["firma_adi", "baslangic_tarihi", "bitis_tarihi", "guncelleme"])


@login_required
@never_cache
@sensitive_post_parameters("tc_kimlik")
@require_http_methods(["GET", "HEAD", "POST"])
def ek1_formu(request: HttpRequest, basvuru_id: int) -> HttpResponse:
    yaz = request.method == "POST"
    maddeler = []
    kaydedildi = False
    with transaction.atomic():
        basvuru = _duzenlenebilir_basvuru(request.user, basvuru_id, kilitle=yaz)
        if basvuru.model_akisi:
            raise Http404
        kayit = getattr(basvuru, "ek1_formu", None)
        if kayit is None:
            kayit = Ek1Formu(
                basvuru=basvuru,
                ogrenci_no=request.user.ogrenci_no,
                eposta=request.user.email,
                ad_soyad=request.user.get_full_name(),
                firma_adi=basvuru.firma_adi,
                baslangic=basvuru.baslangic_tarihi,
                bitis=basvuru.bitis_tarihi,
            )
        form = Ek1GirisFormu(request.POST if yaz else None, instance=kayit)
        if yaz and form.is_valid():
            degisti = not kayit.pk or bool(set(form.changed_data) - _EK2_SORULARI)
            if not kayit.pk or form.has_changed():
                form.save()
                basvuru.ek2_gerekli = ek2_gerekli(
                    kayit.kamu_kurumu, kayit.ucret, kayit.devlet_katkisi
                )
                basvuru.save(update_fields=["ek2_gerekli", "guncelleme"])
            if degisti:
                _form_degisti(basvuru, kayit)
            kaydedildi = True
            maddeler = form.denetle()
            duzeltme = basvuru.durum == Basvuru.Durum.DUZELTME_BEKLIYOR and degisti
            if not form.errors and (duzeltme or request.POST.get("islem") == "olustur"):
                _uretim_iste(basvuru)
                if basvuru.ek2_gerekli and hasattr(basvuru, "ek2_formu"):
                    _uretim_iste(basvuru, _EK2_URETIMI)
                return redirect("basvuru_ayrinti", basvuru_id=basvuru.pk)
        elif not yaz and kayit.pk:
            form = Ek1GirisFormu(model_to_dict(kayit), instance=kayit)
            if form.is_valid():
                maddeler = form.denetle()
    return render(
        request,
        "basvurular/ek1_formu.html",
        {
            "basvuru": basvuru,
            "form": form,
            "maddeler": maddeler,
            "kaydedildi": kaydedildi,
        },
    )


@login_required
@never_cache
@sensitive_post_parameters("vergi_no", "iban")
@require_http_methods(["GET", "HEAD", "POST"])
def ek2_formu(request: HttpRequest, basvuru_id: int) -> HttpResponse:
    yaz = request.method == "POST"
    with transaction.atomic():
        basvurular = _ogrenci_basvurulari(request.user)
        basvuru = get_object_or_404(
            basvurular.select_for_update() if yaz else basvurular, pk=basvuru_id
        )
        if basvuru.model_akisi or not basvuru.ek2_gerekli:
            raise Http404
        if not basvuru.ek2_acik:
            raise PermissionDenied("EK-2 artık değiştirilemez.")
        kayit = getattr(basvuru, "ek2_formu", None) or Ek2Formu(basvuru=basvuru)
        form = Ek2GirisFormu(request.POST if yaz else None, instance=kayit)
        if yaz and form.is_valid():
            if not kayit.pk or form.has_changed():
                form.save()
                _belgeleri_dusur(
                    basvuru, [DenetimIsi.Tur.EK2_URETIM],
                    [Belge.Tur.EK2_URETILEN, Belge.Tur.EK2_PDF],
                )
            _uretim_iste(basvuru, _EK2_URETIMI)
            return redirect("basvuru_ayrinti", basvuru_id=basvuru.pk)
    uretilen = basvuru.belgeler.filter(tur=Belge.Tur.EK2_URETILEN, etkin=True).first()
    return render(
        request,
        "basvurular/ek2_formu.html",
        {"basvuru": basvuru, "form": form, "uretilen": uretilen, "buro": STAJ_BURO_EPOSTA},
        status=400 if form.errors else 200,
    )


@login_required
@require_POST
def devlet_katkisi(request: HttpRequest, basvuru_id: int) -> HttpResponse:
    """K-38 öncesi ücretli başvuruda tek soruluk yanıt; EK-1 düzenlenemese de verilebilir."""
    yanit = request.POST.get("devlet_katkisi")
    if yanit not in ("E", "H"):
        raise PermissionDenied
    with transaction.atomic():
        basvuru = get_object_or_404(
            _ogrenci_basvurulari(request.user).select_for_update(), pk=basvuru_id
        )
        if not basvuru.devlet_katkisi_sorulmadi:
            raise PermissionDenied
        ek1 = basvuru.ek1_formu
        ek1.devlet_katkisi = yanit
        ek1.save(update_fields=["devlet_katkisi"])
        basvuru.ek2_gerekli = ek2_gerekli(ek1.kamu_kurumu, ek1.ucret, yanit)
        basvuru.save(update_fields=["ek2_gerekli", "guncelleme"])
    return redirect("basvuru_ayrinti", basvuru_id=basvuru.pk)


def _ayrintiyi_goster(
    request: HttpRequest,
    basvuru: Basvuru,
    *,
    belge_formu: BelgeFormu | None = None,
    gonderim_formu: GonderimFormu | None = None,
    itiraz_formu: ItirazFormu | None = None,
    kabul_formu: KabulBelgesiFormu | None = None,
    defter_formu: DefterYuklemeFormu | None = None,
    durum_kodu: int = 200,
) -> HttpResponse:
    belgeler = basvuru.belgeler.filter(etkin=True)
    ek1 = next((belge for belge in belgeler if belge.tur == Belge.Tur.EK1_PDF), None)
    son_is = ek1.denetim_isleri.order_by("-pk").first() if ek1 else None
    uretilen = next((b for b in belgeler if b.tur == Belge.Tur.EK1_URETILEN), None)
    imzali = next((b for b in belgeler if b.tur == Belge.Tur.EK1_IMZALI), None)
    sahibi = request.user.pk == basvuru.ogrenci_id and request.user.rol == Kullanici.Rol.OGRENCI
    uretim = (
        DenetimIsi.objects.filter(basvuru=basvuru, tur=DenetimIsi.Tur.EK1_URETIM)
        .order_by("-pk")
        .first()
    )
    on_kontrolde = basvuru.durum == Basvuru.Durum.ON_KONTROLDE
    denetim_hatasi = on_kontrolde and son_is is not None and son_is.durum == DenetimIsi.Durum.HATA
    hoca_kontrolu, onceki_not = basvuru.hoca_kontrolu_ve_onceki_not(basvuru.guncel_inceleme_id())
    maddeler = None
    if imzali:
        son = imzali.denetimsonucu_set.order_by("-pk").first()
        if son:
            maddeler = son.maddeler.all()
    elif not on_kontrolde and son_is is not None and son_is.durum == DenetimIsi.Durum.BITTI:
        maddeler = son_is.sonuc.maddeler.select_related("itiraz")
    if maddeler is not None and hoca_kontrolu is None:
        maddeler = maddeler.exclude(karar_turu=MaddeSonucu.KararTuru.HOCA)
    masa = ogrenci_masasi(basvuru, hoca_kontrolu) if sahibi else None
    eylem = masa["eylem"] if masa else None
    yukleme_hatalari: list[str] = []
    diger_belge_formu = belge_formu
    if eylem and eylem["tur"] == "yukle":
        tur = eylem["belge_turu"]
        yuklenen = {
            Belge.Tur.KABUL_BELGESI: kabul_formu,
            Belge.Tur.DEFTER: defter_formu,
            Belge.Tur.EK1_IMZALI: belge_formu,
            Belge.Tur.EK2_PDF: belge_formu,
            Belge.Tur.DERS_PROGRAMI: belge_formu,
        }[tur]
        genel = tur in (Belge.Tur.EK1_IMZALI, Belge.Tur.EK2_PDF, Belge.Tur.DERS_PROGRAMI)
        bu_form = not genel or (yuklenen and yuklenen.data.get("tur") == tur)
        if yuklenen is not None and bu_form:
            # Hata, masadaki yükleme formunda gösterilir; alttaki genel form temiz kalır.
            yukleme_hatalari = [*yuklenen.non_field_errors(), *yuklenen.errors.get("dosya", [])]
            if genel:
                diger_belge_formu = None
    return render(
        request,
        "basvurular/ayrinti.html",
        {
            "basvuru": basvuru,
            "belgeler": belgeler,
            "model_akisi": basvuru.model_akisi,
            "uretilen": uretilen,
            "imzali": imzali,
            "uretim_suruyor": uretim
            and uretim.durum in (DenetimIsi.Durum.BEKLIYOR, DenetimIsi.Durum.CALISIYOR),
            "uretim_hatasi": uretim and uretim.durum == DenetimIsi.Durum.HATA,
            "duzenlenebilir": (
                basvuru.ogrenci_duzenleyebilir and request.user.rol == Kullanici.Rol.OGRENCI
            ),
            "belge_formu": diger_belge_formu
            or BelgeFormu(model_akisi=basvuru.model_akisi, donem=basvuru.ders_programi_gerekli),
            "masa": masa,
            "defter_bulgulari": ogrenci_bulgulari(basvuru) if sahibi else None,
            "yukleme_hatalari": yukleme_hatalari,
            "gonderim_formu": gonderim_formu if gonderim_formu is not None else GonderimFormu(),
            "itiraz_hatalari": itiraz_formu.errors if itiraz_formu is not None else None,
            "itiraz_edebilir": basvuru.model_akisi
            and request.user.pk == basvuru.ogrenci_id
            and request.user.rol == Kullanici.Rol.OGRENCI,
            "denetim_suruyor": on_kontrolde and not denetim_hatasi,
            "denetim_hatasi": denetim_hatasi,
            "maddeler": maddeler if maddeler is not None else (),
            "hoca_kontrolu": hoca_kontrolu,
            "onceki_duzeltme_notu": onceki_not,
            "liste": "basvurularim" if _rol_sayfasi(request.user) == "basvurularim" else "komisyon",
        },
        status=durum_kodu,
    )


@login_required
@never_cache
@require_safe
def basvuru_ayrinti(request: HttpRequest, basvuru_id: int) -> HttpResponse:
    basvuru = get_object_or_404(_gorulebilen_basvurular(request.user), pk=basvuru_id)
    return _ayrintiyi_goster(request, basvuru)


@login_required
@require_POST
def belge_yukle(request: HttpRequest, basvuru_id: int) -> HttpResponse:
    tur = request.POST.get("tur")
    if tur == Belge.Tur.KABUL_BELGESI:
        return _kabul_belgesi_yukle(request, basvuru_id)
    if tur == Belge.Tur.DEFTER:
        return _defter_yukle(request, basvuru_id)
    belge = Belge(yukleyen=request.user)
    with belge_islemi(belge):
        basvuru = _duzenlenebilir_basvuru(request.user, basvuru_id, kilitle=True)
        form = BelgeFormu(
            request.POST, request.FILES, model_akisi=basvuru.model_akisi,
            donem=basvuru.ders_programi_gerekli,
        )
        if form.is_valid():
            belge.basvuru = basvuru
            belge.tur = form.cleaned_data["tur"]
            if (
                belge.tur == Belge.Tur.EK1_IMZALI
                and not basvuru.belgeler.filter(tur=Belge.Tur.EK1_URETILEN, etkin=True).exists()
            ):
                form.add_error(None, f"Önce güncel {basvuru.form_adi} formunu oluşturun.")
            elif belge.tur == Belge.Tur.EK1_IMZALI and _reddedilen_ek1_mi(
                basvuru, form.cleaned_data["dosya"]
            ):
                form.add_error(
                    None, f"Bu {basvuru.form_adi} nüshası geçersiz sayıldı. {YENI_NUSHA}"
                )
            elif belge.tur == Belge.Tur.EK2_PDF and (hata := _ek2_yukleme_hatasi(
                basvuru, form.cleaned_data["dosya"]
            )):
                form.add_error(None, hata)
            else:
                belge_kaydet(belge, form.cleaned_data["dosya"])
                return redirect("basvuru_ayrinti", basvuru_id=basvuru.pk)
    return _ayrintiyi_goster(request, basvuru, belge_formu=form, durum_kodu=400)


def _ek2_yukleme_hatasi(basvuru: Basvuru, dosya: UploadedFile) -> str | None:
    """İmzalı EK-2 yalnız sistemin güncel EK-2'sinden gelir; düşürülen nüsha geri yüklenemez."""
    if not basvuru.model_akisi and not (
        basvuru.ek2_gerekli
        and hasattr(basvuru, "ek2_formu")
        and basvuru.belgeler.filter(tur=Belge.Tur.EK2_URETILEN, etkin=True).exists()
    ):
        return "Önce EK-2 formunu doldurup EK-2'yi oluşturun."
    if _dusen_nusha_mi(basvuru, Belge.Tur.EK2_PDF, dosya):
        return f"Bu EK-2 nüshası geçersiz sayıldı. {YENI_NUSHA}"
    return None


def _dusen_nusha_mi(
    basvuru: Basvuru, tur: str, dosya: UploadedFile, yuklenme_siniri: object = None
) -> bool:
    """Geçersiz sayılıp düşürülen nüshanın aynısı mı (aynı dosya yeniden yüklenemez)."""
    ozet = sha256()
    for parca in dosya.chunks():
        ozet.update(parca)
    dosya.seek(0)
    eski = basvuru.belgeler.filter(tur=tur, etkin=False, sha256=ozet.hexdigest())
    if yuklenme_siniri is not None:
        eski = eski.filter(yukleme_zamani__lte=yuklenme_siniri)
    return eski.exists()


def _reddedilen_ek1_mi(basvuru: Basvuru, dosya: UploadedFile) -> bool:
    """K-39 eki: komisyonun son kontrolde imza/kaşe için reddettiği nüsha geri yüklenemez.
    (Form değişince düşen nüsha engellenmez; o yeni EK-1 ile zaten uyuşmaz, komisyon görür.)"""
    kontrol = basvuru.hoca_kontrolleri.first()
    if kontrol is None or not any(
        getattr(kontrol, alan) == HocaKontrolu.Secim.UYGUN_DEGIL
        for alan in HocaKontrolu.MADDELER
    ):
        return False
    return _dusen_nusha_mi(basvuru, Belge.Tur.EK1_IMZALI, dosya, kontrol.olusturma)


def _kabul_belgesi_yukle(request: HttpRequest, basvuru_id: int) -> HttpResponse:
    belge = Belge(yukleyen=request.user, tur=Belge.Tur.KABUL_BELGESI)
    with belge_islemi(belge):
        basvuru = get_object_or_404(
            _ogrenci_basvurulari(request.user).select_for_update(), pk=basvuru_id
        )
        if basvuru.durum != Basvuru.Durum.BUROYA_GONDERILDI:
            raise PermissionDenied("Bu durumda kabul belgesi yüklenemez.")
        form = KabulBelgesiFormu(request.POST, request.FILES)
        if form.is_valid():
            belge.basvuru = basvuru
            belge_kaydet(belge, form.cleaned_data["dosya"])
            basvuru.kabul_belgesi_yuklendi(request.user)
            basvuru.save(update_fields=["durum"])
            # K2: başlangıç günü geçmişse günlük kontrolü beklemeden staj başlar.
            if basvuru.baslangic_tarihi and basvuru.baslangic_tarihi <= timezone.localdate():
                basvuru.staji_baslat(OtomatikIslem.IS_AKISI)
                basvuru.save(update_fields=["durum"])
            return redirect("basvuru_ayrinti", basvuru_id=basvuru.pk)
    return _ayrintiyi_goster(request, basvuru, kabul_formu=form, durum_kodu=400)


def _defter_yukle(request: HttpRequest, basvuru_id: int) -> HttpResponse:
    belge = Belge(yukleyen=request.user, tur=Belge.Tur.DEFTER)
    with belge_islemi(belge):
        basvuru = get_object_or_404(
            _ogrenci_basvurulari(request.user).select_for_update(), pk=basvuru_id
        )
        if basvuru.durum == Basvuru.Durum.STAJDA:
            gecis = basvuru.defter_yukle
        elif basvuru.durum == Basvuru.Durum.DEFTER_DUZELTME:
            gecis = basvuru.defteri_yeniden_yukle
        else:
            raise PermissionDenied("Bu durumda defter yüklenemez.")
        form = DefterYuklemeFormu(request.POST, request.FILES)
        if form.is_valid():
            belge.basvuru = basvuru
            belge_kaydet(belge, form.cleaned_data["dosya"])
            gecis(request.user)
            basvuru.save(update_fields=["durum"])
            belge_bulgulari(belge, basvuru)  # Ö7: ön kontrol yüklemede bir kez hesaplanır
            return redirect("basvuru_ayrinti", basvuru_id=basvuru.pk)
    return _ayrintiyi_goster(request, basvuru, defter_formu=form, durum_kodu=400)


@login_required
@require_POST
def basvuru_gonder(request: HttpRequest, basvuru_id: int) -> HttpResponse:
    form = GonderimFormu(request.POST)
    with transaction.atomic():
        basvuru = _duzenlenebilir_basvuru(request.user, basvuru_id, kilitle=True)
        form.is_valid()
        belgeler = {b.tur: b for b in basvuru.belgeler.filter(etkin=True)}
        if basvuru.model_akisi:
            for tur in (Belge.Tur.EK1_PDF, Belge.Tur.EK1_EXCEL):
                if tur not in belgeler:
                    form.add_error(None, f"{tur.label} belgesini yükleyin.")
            if not (basvuru.firma_adi and basvuru.baslangic_tarihi and basvuru.bitis_tarihi):
                form.add_error(None, "Başvuru bilgilerini tamamlayın.")
        else:
            kayit = getattr(basvuru, "ek1_formu", None)
            if kayit is None:
                form.add_error(None, f"{basvuru.form_adi} formunu doldurun.")
            else:
                giris = Ek1GirisFormu(model_to_dict(kayit), instance=kayit)
                if giris.is_valid():
                    maddeler = giris.denetle()
                if giris.errors:
                    form.add_error(
                        None,
                        giris.non_field_errors().as_data()
                        or f"{basvuru.form_adi} formundaki hataları düzeltin.",
                    )
            if Belge.Tur.EK1_IMZALI not in belgeler:
                form.add_error(None, f"İmzalı {basvuru.form_adi} nüshasını PDF olarak yükleyin.")
            # K-31: hoca elle bakar; sistem ders programını yorumlamaz.
            if basvuru.ders_programi_gerekli and Belge.Tur.DERS_PROGRAMI not in belgeler:
                form.add_error(
                    None, DERS_PROGRAMI_EKSIK if basvuru.donem_staji else TRANSKRIPT_EKSIK
                )
        if EK2_ENGELLER and (eksik := ek2_eksigi(basvuru, belgeler)):
            form.add_error(None, _EK2_EKSIK_METNI[eksik])
        if not form.errors:
            if basvuru.durum == Basvuru.Durum.TASLAK:
                basvuru.gonder(request.user)
            else:
                basvuru.yeniden_gonder(request.user)
            basvuru.aydinlatma_okuma_zamani = timezone.now()
            basvuru.save(update_fields=["aydinlatma_okuma_zamani"])
            if not basvuru.model_akisi:
                maddeleri_kaydet(belgeler[Belge.Tur.EK1_IMZALI], maddeler)
                basvuru.on_kontrol_temiz(OtomatikIslem.ON_KONTROL)
                basvuru.save(update_fields=["durum"])
            return redirect("basvuru_ayrinti", basvuru_id=basvuru.pk)
    return _ayrintiyi_goster(request, basvuru, gonderim_formu=form, durum_kodu=400)


@login_required
@require_POST
@transaction.atomic
def itiraz_birak(request: HttpRequest, basvuru_id: int, madde_id: int) -> HttpResponse:
    basvuru = get_object_or_404(_ogrenci_basvurulari(request.user), pk=basvuru_id)
    madde = get_object_or_404(
        MaddeSonucu.objects.select_for_update(of=("self",)),
        pk=madde_id,
        sonuc__belge__basvuru=basvuru,
    )
    if not madde.itiraz_edilebilir or basvuru.durum in Basvuru.KAPALI_DURUMLAR:
        raise PermissionDenied("Bu madde sonucuna itiraz bırakılamaz.")

    form = ItirazFormu(request.POST)
    if form.is_valid():
        _, olusturuldu = Itiraz.objects.get_or_create(
            madde_sonucu=madde, defaults={"metin": form.cleaned_data["metin"]}
        )
        if olusturuldu:
            return redirect("basvuru_ayrinti", basvuru_id=basvuru.pk)
        form.add_error("metin", "Bu madde için zaten bir itiraz bıraktınız.")
    return _ayrintiyi_goster(request, basvuru, itiraz_formu=form, durum_kodu=400)


# W-40: üye olurken okunur; girişsiz açılır.
@require_safe
def aydinlatma_metni(request: HttpRequest) -> HttpResponse:
    return render(request, "basvurular/aydinlatma.html")


@never_cache
@require_safe
def belge_indir(
    request: HttpRequest, belge_id: int | None = None, paket_id: int | None = None,
    paket_turu: str = GonderimPaketi.Tur.BURO,
) -> FileResponse:
    kullanici = request.user
    if paket_id is not None:
        if not isinstance(kullanici, Kullanici) or not kullanici.is_active:
            raise Http404
        if kullanici.rol != Kullanici.Rol.KOMISYON:
            raise Http404
        paket = get_object_or_404(GonderimPaketi, pk=paket_id, tur=paket_turu)
        erisim = BelgeErisimKaydi(paket=paket, kullanici=kullanici)
        dosya_alani, ad, content_type = paket.dosya, paket.dosya_adi, XLSX_ICERIK_TURU
    else:
        belge = get_object_or_404(
            Belge, pk=belge_id, basvuru__in=_gorulebilen_basvurular(kullanici)
        )
        # Ö5 (KVKK özel nitelikli veri): sağlık raporunu yalnız sahibi ve komisyon üyesi açar.
        if belge.tur == Belge.Tur.SAGLIK_RAPORU and not (
            kullanici.rol == Kullanici.Rol.KOMISYON or kullanici.pk == belge.basvuru.ogrenci_id
        ):
            raise Http404
        erisim = BelgeErisimKaydi(belge=belge, kullanici=kullanici)
        dosya_alani, ad, content_type = belge.dosya, belge.ozgun_ad, "application/pdf"
        if belge.tur == Belge.Tur.EK1_EXCEL:
            content_type = XLSX_ICERIK_TURU
        elif ad.lower().endswith(".docx"):
            content_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    try:
        dosya = dosya_alani.open("rb")
    except FileNotFoundError as hata:
        raise Http404 from hata
    goruntule = content_type == "application/pdf" and request.GET.get("goruntule") == "1"
    yanit = FileResponse(
        dosya, as_attachment=not goruntule, filename=ad, content_type=content_type
    )
    if goruntule:
        yanit.headers["X-Frame-Options"] = "SAMEORIGIN"
    try:
        if paket_id is None or request.method == "GET":
            erisim.save()
    except Exception:
        yanit.close()
        raise
    return yanit
