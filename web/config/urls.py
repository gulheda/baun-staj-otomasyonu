from basvurular.hesap import COK_DENEME, say, sinirda
from django.contrib import admin
from django.db import DatabaseError, connection
from django.http import HttpRequest, HttpResponse
from django.urls import include, path
from django.views.decorators.cache import never_cache


@never_cache
def saglik(request: HttpRequest) -> HttpResponse:
    # Kimlik istemez; hata ayrıntısı yanıta yazılmaz.
    try:
        with connection.cursor() as imlec:
            imlec.execute("SELECT 1")
    except DatabaseError:
        return HttpResponse("hata", status=503, content_type="text/plain")
    return HttpResponse("tamam", content_type="text/plain")


def yonetim_girisi(request: HttpRequest) -> HttpResponse:
    """W-40: /admin/login/ de öğrenci girişiyle aynı başarısız deneme sınırına tabidir."""
    eposta = request.POST.get("username", "") if request.method == "POST" else ""
    if request.method == "POST" and sinirda("giris", request, eposta):
        return HttpResponse(COK_DENEME, status=429, content_type="text/plain; charset=utf-8")
    yanit = admin.site.login(request)
    if request.method == "POST" and yanit.status_code == 200:  # başarısız giriş yeniden çizilir
        say("giris", request, eposta)
    return yanit


urlpatterns = [
    path("saglik/", saglik, name="saglik"),
    path("admin/login/", yonetim_girisi),
    path("admin/", admin.site.urls),
    path("", include("basvurular.urls")),
]
