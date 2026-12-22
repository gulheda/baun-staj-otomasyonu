from hashlib import sha256

from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import AnonymousUser
from django.contrib.auth.views import LoginView
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import QuerySet
from django.http import FileResponse, Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from .forms import BasvuruFormu, BelgeFormu, GonderimFormu, ItirazFormu
from .models import Basvuru, Belge, BelgeErisimKaydi, DenetimIsi, Itiraz, Kullanici, MaddeSonucu


def _rol_sayfasi(kullanici: Kullanici) -> str:
    if kullanici.rol == Kullanici.Rol.OGRENCI:
        return "basvurularim"
    if kullanici.rol in {Kullanici.Rol.KOMISYON, Kullanici.Rol.YONETICI}:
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


def _duzenlenebilir_basvuru(
    kullanici: Kullanici, basvuru_id: int, *, kilitle: bool
) -> Basvuru:
    basvurular = _ogrenci_basvurulari(kullanici)
    if kilitle:
        basvurular = basvurular.select_for_update()
    basvuru = get_object_or_404(basvurular, pk=basvuru_id)
    if not basvuru.ogrenci_duzenleyebilir:
        raise PermissionDenied("Bu başvuru öğrenci tarafından değiştirilemez.")
    return basvuru


class GirisView(LoginView):
    template_name = "basvurular/giris.html"

    def get_success_url(self) -> str:
        return reverse(_rol_sayfasi(self.request.user))


@login_required
def anasayfa(request: HttpRequest) -> HttpResponse:
    return redirect(_rol_sayfasi(request.user))


@login_required
def basvurularim(request: HttpRequest) -> HttpResponse:
    return render(
        request,
        "basvurular/liste.html",
        {
            "baslik": "Başvurularım",
            "basvurular": _ogrenci_basvurulari(request.user),
            "yeni_basvuru": True,
        },
    )


@login_required
def komisyon(request: HttpRequest) -> HttpResponse:
    if _rol_sayfasi(request.user) != "komisyon":
        raise PermissionDenied
    return render(
        request,
        "basvurular/liste.html",
        {"baslik": "Komisyon başvuruları", "basvurular": Basvuru.objects.all()},
    )


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def basvuru_yeni(request: HttpRequest) -> HttpResponse:
    if _rol_sayfasi(request.user) != "basvurularim":
        raise PermissionDenied
    form = BasvuruFormu(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        form.instance.ogrenci = request.user
        basvuru = form.save()
        return redirect("basvuru_ayrinti", basvuru_id=basvuru.pk)
    return render(request, "basvurular/basvuru_formu.html", {"form": form, "basvuru": None})


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def basvuru_duzenle(request: HttpRequest, basvuru_id: int) -> HttpResponse:
    guncelleme = request.method == "POST"
    with transaction.atomic():
        basvuru = _duzenlenebilir_basvuru(request.user, basvuru_id, kilitle=guncelleme)
        form = BasvuruFormu(request.POST if guncelleme else None, instance=basvuru)
        if guncelleme and form.is_valid():
            form.save()
            return redirect("basvuru_ayrinti", basvuru_id=basvuru.pk)
    return render(request, "basvurular/basvuru_formu.html", {"form": form, "basvuru": basvuru})


def _ayrintiyi_goster(
    request: HttpRequest,
    basvuru: Basvuru,
    *,
    belge_formu: BelgeFormu | None = None,
    gonderim_formu: GonderimFormu | None = None,
    itiraz_formu: ItirazFormu | None = None,
    durum_kodu: int = 200,
) -> HttpResponse:
    belgeler = basvuru.belgeler.filter(etkin=True)
    ek1 = next((belge for belge in belgeler if belge.tur == Belge.Tur.EK1_PDF), None)
    son_is = ek1.denetim_isleri.order_by("-pk").first() if ek1 else None
    on_kontrolde = basvuru.durum == Basvuru.Durum.ON_KONTROLDE
    denetim_hatasi = on_kontrolde and son_is is not None and son_is.durum == DenetimIsi.Durum.HATA
    maddeler = ()
    if not on_kontrolde and son_is is not None and son_is.durum == DenetimIsi.Durum.BITTI:
        maddeler = son_is.sonuc.maddeler.select_related("itiraz")
    return render(
        request,
        "basvurular/ayrinti.html",
        {
            "basvuru": basvuru,
            "belgeler": belgeler,
            "duzenlenebilir": (
                basvuru.ogrenci_duzenleyebilir and request.user.rol == Kullanici.Rol.OGRENCI
            ),
            "belge_formu": belge_formu if belge_formu is not None else BelgeFormu(),
            "gonderim_formu": gonderim_formu if gonderim_formu is not None else GonderimFormu(),
            "itiraz_hatalari": itiraz_formu.errors if itiraz_formu is not None else None,
            "itiraz_edebilir": request.user.pk == basvuru.ogrenci_id
            and request.user.rol == Kullanici.Rol.OGRENCI,
            "denetim_suruyor": on_kontrolde and not denetim_hatasi,
            "denetim_hatasi": denetim_hatasi,
            "maddeler": maddeler,
            "liste": _rol_sayfasi(request.user),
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
    form = BelgeFormu(request.POST, request.FILES)
    belge = None
    kayit_yolu = None
    try:
        with transaction.atomic():
            basvuru = _duzenlenebilir_basvuru(request.user, basvuru_id, kilitle=True)
            if form.is_valid():
                dosya = form.cleaned_data["dosya"]
                tur = form.cleaned_data["tur"]
                ozet = sha256()
                for parca in dosya.chunks():
                    ozet.update(parca)
                dosya.seek(0)
                belge = Belge(
                    basvuru=basvuru,
                    tur=tur,
                    ozgun_ad=dosya.name,
                    boyut=dosya.size,
                    sha256=ozet.hexdigest(),
                    yukleyen=request.user,
                )
                alan = belge.dosya.field
                depo = belge.dosya.storage
                hedef = alan.generate_filename(belge, dosya.name)
                kayit_yolu = depo.get_available_name(hedef, max_length=alan.max_length)
                kayit_yolu = depo.save(kayit_yolu, dosya, max_length=alan.max_length)
                belge.dosya = kayit_yolu
                basvuru.belgeler.filter(tur=tur, etkin=True).update(etkin=False)
                belge.save()
    except Exception:
        if kayit_yolu is not None:
            depo.delete(kayit_yolu)
        raise
    if belge is not None:
        return redirect("basvuru_ayrinti", basvuru_id=basvuru.pk)
    return _ayrintiyi_goster(request, basvuru, belge_formu=form, durum_kodu=400)


@login_required
@require_POST
def basvuru_gonder(request: HttpRequest, basvuru_id: int) -> HttpResponse:
    form = GonderimFormu(request.POST)
    with transaction.atomic():
        basvuru = _duzenlenebilir_basvuru(request.user, basvuru_id, kilitle=True)
        form.is_valid()
        etkin_turler = set(basvuru.belgeler.filter(etkin=True).values_list("tur", flat=True))
        for tur in (Belge.Tur.EK1_PDF, Belge.Tur.EK1_EXCEL):
            if tur not in etkin_turler:
                form.add_error(None, f"{tur.label} belgesini yükleyin.")
        if not (basvuru.firma_adi and basvuru.baslangic_tarihi and basvuru.bitis_tarihi):
            form.add_error(None, "Başvuru bilgilerini tamamlayın.")
        if not form.errors:
            if basvuru.durum == Basvuru.Durum.TASLAK:
                basvuru.gonder(request.user)
            else:
                basvuru.yeniden_gonder(request.user)
            basvuru.aydinlatma_okuma_zamani = timezone.now()
            basvuru.save(update_fields=["aydinlatma_okuma_zamani"])
            return redirect("basvuru_ayrinti", basvuru_id=basvuru.pk)
    return _ayrintiyi_goster(request, basvuru, gonderim_formu=form, durum_kodu=400)


@login_required
@require_POST
def itiraz_birak(request: HttpRequest, basvuru_id: int, madde_id: int) -> HttpResponse:
    basvuru = get_object_or_404(_ogrenci_basvurulari(request.user), pk=basvuru_id)
    madde = get_object_or_404(MaddeSonucu, pk=madde_id, sonuc__belge__basvuru=basvuru)
    if not madde.itiraz_edilebilir:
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


@login_required
@require_safe
def aydinlatma_metni(request: HttpRequest) -> HttpResponse:
    return render(request, "basvurular/aydinlatma.html")


@never_cache
@require_safe
def belge_indir(request: HttpRequest, belge_id: int) -> FileResponse:
    belge = get_object_or_404(
        Belge, pk=belge_id, basvuru__in=_gorulebilen_basvurular(request.user)
    )
    try:
        dosya = belge.dosya.open("rb")
    except FileNotFoundError as hata:
        raise Http404 from hata
    excel = belge.tur == Belge.Tur.EK1_EXCEL
    content_type = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        if excel
        else "application/pdf"
    )
    goruntule = not excel and request.GET.get("goruntule") == "1"
    yanit = FileResponse(
        dosya, as_attachment=not goruntule, filename=belge.ozgun_ad, content_type=content_type
    )
    try:
        BelgeErisimKaydi.objects.create(belge=belge, kullanici=request.user)
    except Exception:
        yanit.close()
        raise
    return yanit
