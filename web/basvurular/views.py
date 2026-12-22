from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse

from .models import Basvuru, Kullanici


def _rol_sayfasi(kullanici: Kullanici) -> str:
    if kullanici.rol == Kullanici.Rol.OGRENCI:
        return "basvurularim"
    if kullanici.rol in {Kullanici.Rol.KOMISYON, Kullanici.Rol.YONETICI}:
        return "komisyon"
    raise PermissionDenied


class GirisView(LoginView):
    template_name = "basvurular/giris.html"

    def get_success_url(self) -> str:
        return reverse(_rol_sayfasi(self.request.user))


@login_required
def anasayfa(request: HttpRequest) -> HttpResponse:
    return redirect(_rol_sayfasi(request.user))


@login_required
def basvurularim(request: HttpRequest) -> HttpResponse:
    if _rol_sayfasi(request.user) != "basvurularim":
        raise PermissionDenied
    return render(
        request,
        "basvurular/liste.html",
        {"baslik": "Başvurularım", "basvurular": request.user.basvurular.all()},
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
