from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

urlpatterns = [
    path("", views.anasayfa, name="anasayfa"),
    path("giris/", views.GirisView.as_view(), name="giris"),
    path("cikis/", LogoutView.as_view(next_page="giris"), name="cikis"),
    path("basvurularim/", views.basvurularim, name="basvurularim"),
    path("komisyon/", views.komisyon, name="komisyon"),
]
