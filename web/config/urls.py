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


urlpatterns = [
    path("saglik/", saglik, name="saglik"),
    path("admin/", admin.site.urls),
    path("", include("basvurular.urls")),
]
