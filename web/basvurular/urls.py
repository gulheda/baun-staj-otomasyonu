from django.contrib.auth.views import LogoutView
from django.urls import path

from . import komisyon, views

urlpatterns = [
    path("", views.anasayfa, name="anasayfa"),
    path("giris/", views.GirisView.as_view(), name="giris"),
    path("cikis/", LogoutView.as_view(next_page="giris"), name="cikis"),
    path("basvurularim/", views.basvurularim, name="basvurularim"),
    path("basvurularim/yeni/", views.basvuru_yeni, name="basvuru_yeni"),
    path("basvurular/<int:basvuru_id>/", views.basvuru_ayrinti, name="basvuru_ayrinti"),
    path("basvurular/<int:basvuru_id>/ek1/", views.ek1_formu, name="ek1_formu"),
    path("basvurular/<int:basvuru_id>/duzenle/", views.basvuru_duzenle, name="basvuru_duzenle"),
    path("basvurular/<int:basvuru_id>/belge-yukle/", views.belge_yukle, name="belge_yukle"),
    path("basvurular/<int:basvuru_id>/gonder/", views.basvuru_gonder, name="basvuru_gonder"),
    path(
        "basvurular/<int:basvuru_id>/maddeler/<int:madde_id>/itiraz/",
        views.itiraz_birak,
        name="itiraz_birak",
    ),
    path("belgeler/<int:belge_id>/indir/", views.belge_indir, name="belge_indir"),
    path("aydinlatma/", views.aydinlatma_metni, name="aydinlatma_metni"),
    path("komisyon/", komisyon.liste, name="komisyon"),
    path(
        "komisyon/basvuru/<int:basvuru_id>/", komisyon.ayrinti, name="komisyon_basvuru_ayrinti"
    ),
]
