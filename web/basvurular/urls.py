from django.contrib.auth.views import LogoutView
from django.urls import path

from . import aktar, bilgi, bot, buro, defter, hesap, komisyon, talepler, views
from .models import GonderimPaketi

urlpatterns = [
    path("", views.anasayfa, name="anasayfa"),
    path("giris/", views.GirisView.as_view(), name="giris"),
    path("giris/tanitim/", views.tanitim_giris, name="tanitim_giris"),
    path("cikis/", LogoutView.as_view(next_page="giris"), name="cikis"),
    path("uye-ol/", hesap.uye_ol, name="uye_ol"),
    path("uye-ol/gonderildi/", hesap.uye_ol_gonderildi, name="uye_ol_gonderildi"),
    path("uye-ol/dogrula/<uidb64>/<token>/", hesap.hesap_dogrula, name="hesap_dogrula"),
    path("sifremi-unuttum/", hesap.sifre_sifirla, name="sifre_sifirla"),
    path(
        "sifremi-unuttum/gonderildi/", hesap.sifre_sifirla_gonderildi,
        name="sifre_sifirla_gonderildi",
    ),
    path("sifre/<uidb64>/<token>/", hesap.sifre_yenile, name="sifre_yenile"),
    path("sifre/yenilendi/", hesap.sifre_yenilendi, name="sifre_yenilendi"),
    path("soru/", bot.soru_sor, name="soru_sor"),
    path("soru/sorularim/", bot.sorularim, name="sorularim"),
    path("soru/<int:soru_id>/", bot.soru_ayrinti, name="soru_ayrinti"),
    path("sss/", bot.sik_sorulanlar, name="sss"),
    path("bilgi/", bilgi.bilgi, name="bilgi"),
    path("komisyon/sorular/", bot.komisyon_sorulari, name="komisyon_sorulari"),
    path("komisyon/sorular/<int:soru_id>/", bot.soru_islem, name="soru_islem"),
    path("basvurularim/", views.basvurularim, name="basvurularim"),
    path("basvurularim/yeni/", views.basvuru_yeni, name="basvuru_yeni"),
    path("basvurular/<int:basvuru_id>/", views.basvuru_ayrinti, name="basvuru_ayrinti"),
    path("basvurular/<int:basvuru_id>/ek1/", views.ek1_formu, name="ek1_formu"),
    path("basvurular/<int:basvuru_id>/ek2/", views.ek2_formu, name="ek2_formu"),
    path(
        "basvurular/<int:basvuru_id>/devlet-katkisi/", views.devlet_katkisi, name="devlet_katkisi"
    ),
    path("basvurular/<int:basvuru_id>/duzenle/", views.basvuru_duzenle, name="basvuru_duzenle"),
    path("basvurular/<int:basvuru_id>/belge-yukle/", views.belge_yukle, name="belge_yukle"),
    path("basvurular/<int:basvuru_id>/gonder/", views.basvuru_gonder, name="basvuru_gonder"),
    path("basvurular/<int:basvuru_id>/geri-cek/", talepler.geri_cek, name="basvuru_geri_cek"),
    path("basvurular/<int:basvuru_id>/talep/", talepler.talep_ac, name="talep_ac"),
    path("basvurular/<int:basvuru_id>/rapor/", talepler.rapor_bildir, name="rapor_bildir"),
    path(
        "basvurular/<int:basvuru_id>/maddeler/<int:madde_id>/itiraz/",
        views.itiraz_birak,
        name="itiraz_birak",
    ),
    path("belgeler/<int:belge_id>/indir/", views.belge_indir, name="belge_indir"),
    path(
        "belgeler/<int:belge_id>/sayfa/<int:sayfa_no>/", defter.sayfa_resmi, name="defter_sayfa"
    ),
    path("aydinlatma/", views.aydinlatma_metni, name="aydinlatma_metni"),
    path("komisyon/", komisyon.liste, name="komisyon"),
    path("komisyon/masa/", komisyon.ana_masa, name="ana_masa"),
    path("komisyon/aktar/", aktar.secim, name="aktar_secim"),
    path(
        "komisyon/aktar/<int:paket_id>/indir/", views.belge_indir,
        {"paket_turu": GonderimPaketi.Tur.AKTARIM}, name="aktar_paket_indir",
    ),
    path("komisyon/buro/", buro.secim, name="buro_secim"),
    path("komisyon/buro/<int:paket_id>/indir/", views.belge_indir, name="buro_paket_indir"),
    path(
        "komisyon/buro/<int:paket_id>/elle-isaretle/", buro.elle_isaretle, name="buro_elle_isaretle"
    ),
    path(
        "komisyon/basvuru/<int:basvuru_id>/", komisyon.ayrinti, name="komisyon_basvuru_ayrinti"
    ),
    path("komisyon/basvuru/<int:basvuru_id>/defter/", defter.incele, name="defter_incele"),
    path(
        "komisyon/basvuru/<int:basvuru_id>/eski-staj1/", talepler.eski_staj1_gun,
        name="eski_staj1_gun",
    ),
    path("komisyon/talepler/", talepler.komisyon_talepleri, name="komisyon_talepleri"),
    path("komisyon/talepler/<int:talep_id>/", talepler.talep_karar, name="komisyon_talep"),
]
