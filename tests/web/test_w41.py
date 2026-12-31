"""W-41: 31.12.2026 denetiminin (bilgi, mimari, canlı) düzeltmeleri."""

from datetime import date, timedelta
from pathlib import Path

import pytest
from basvurular import aktar
from basvurular.bildirimler import bekleyen_bildirimi_gonder, talep_bildirimi
from basvurular.models import (
    Basvuru,
    Belge,
    Bildirim,
    Ek1Formu,
    Kullanici,
    OtomatikIslem,
    Talep,
)
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from test_basvuru_belgeleri import PDF
from test_ek1_formu import basvuru as basvuru  # noqa: F401  (fikstür)
from test_ek2_formu import _ek1_kaydet, _komisyona_gonder

pytestmark = pytest.mark.django_db
D = Basvuru.Durum


@pytest.fixture(autouse=True)
def medya(settings, tmp_path: Path) -> None:
    settings.MEDIA_ROOT = tmp_path


def _kayit(ogrenci: Kullanici, durum: str, **ek: object) -> Basvuru:
    # 13.07–07.08.2026: 15 Temmuz (bayram) ve pazarlar sayılmaz; 19 iş günü.
    return Basvuru.objects.create(
        ogrenci=ogrenci, durum=durum, staj_turu=ek.pop("staj_turu", Basvuru.StajTuru.ZORUNLU_1),
        firma_adi="Örnek Firma", baslangic_tarihi=date(2026, 7, 13),
        bitis_tarihi=date(2026, 8, 7), **ek,
    )


def _ek1(kayit: Basvuru, **ek: object) -> Ek1Formu:
    return Ek1Formu.objects.create(
        basvuru=kayit, calisan_sayisi=10, muhendis_sayisi=2, tc_kimlik="10000000146",
        baslangic=kayit.baslangic_tarihi, bitis=kayit.bitis_tarihi, cumartesi="H", **ek,
    )


def _satir(kayit: Basvuru) -> tuple:
    return next(aktar._excel_satirlari([aktar._tamamlanan_basvurular().get(pk=kayit.pk)]))


# --- Ö2: hesaptaki numara ve ad dışa aktarıma gider; fark komisyona gösterilir -------------


def test_aktarim_hesaptaki_numara_ve_adi_kullanir_fark_uyarilir(
    client: Client, komisyon: Kullanici
) -> None:
    ogr = Kullanici.objects.create_user(
        "202312345678@ogr.balikesir.edu.tr", ogrenci_no="202312345678",
        first_name="Deniz", last_name="IŞIK",
    )
    kayit = _kayit(ogr, D.TAMAMLANDI)
    _ek1(kayit, ogrenci_no="209999999999", ad_soyad="Başka Biri")
    satir = _satir(kayit)
    assert satir[1:3] == ("202312345678", "Deniz IŞIK")
    client.force_login(komisyon)
    sayfa = client.get(reverse("komisyon_basvuru_ayrinti", args=[kayit.pk])).text
    assert "Öğrenci numarası: EK-1&#x27;de 209999999999, hesapta 202312345678" in sayfa
    assert "Ad soyad: EK-1&#x27;de Başka Biri" in sayfa
    # Büyük/küçük harf ve Türkçe I farkı uyarı sayılmaz.
    Ek1Formu.objects.filter(basvuru=kayit).update(ogrenci_no="202312345678", ad_soyad="deniz ışık")
    kayit = Basvuru.objects.get(pk=kayit.pk)
    assert kayit.kimlik_farklari == []


# --- Ö3 (K-39): kabul edilen gün = iş günü − onaylı rapor; Staj I ayrı sütun ---------------


def test_aktarim_rapor_gunlerini_duser_ve_staj1_gununu_yazar(ogrenci: Kullanici) -> None:
    kayit = _kayit(
        ogrenci, D.TAMAMLANDI, staj_turu=Basvuru.StajTuru.ZORUNLU_2,
        eski_staj1=True, eski_staj1_gun=18,
    )
    _ek1(kayit)
    Talep.objects.create(
        basvuru=kayit, tur=Talep.Tur.RAPOR, durum=Talep.Durum.KABUL,
        rapor_baslangic=date(2026, 7, 20), rapor_bitis=date(2026, 7, 24),
    )
    Talep.objects.create(  # reddedilen rapor sayılmaz
        basvuru=kayit, tur=Talep.Tur.RAPOR, durum=Talep.Durum.RET,
        rapor_baslangic=date(2026, 7, 27), rapor_bitis=date(2026, 7, 28),
    )
    satir = _satir(kayit)
    assert aktar._BASLIKLAR[6] == "Kabul Edilen Gün" and satir[6] == 19 - 5
    assert aktar._BASLIKLAR[-1] == "Staj I Kabul Edilen Gün" and satir[-1] == 18


# --- Ö4: kapatılmış komisyon hesabına e-posta gitmez ---------------------------------------


def test_pasif_komisyon_uyesine_eposta_gitmez(ogrenci: Kullanici, komisyon: Kullanici) -> None:
    Kullanici.objects.create_user("eski@ornek.test", rol=Kullanici.Rol.KOMISYON, is_active=False)
    kayit = _kayit(ogrenci, D.ON_KONTROLDE)
    kayit.on_kontrol_temiz(OtomatikIslem.ON_KONTROL)
    kayit.save(update_fields=["durum"])
    talep_bildirimi(Talep.objects.create(basvuru=kayit, tur=Talep.Tur.TARIH, gerekce="x"))
    alicilar = set(Bildirim.objects.values_list("alici_eposta", flat=True))
    assert "eski@ornek.test" not in alicilar and komisyon.email in alicilar
    # Kuyruğa yazıldıktan sonra kapatılan hesaba da gönderilmez.
    Kullanici.objects.filter(pk=komisyon.pk).update(is_active=False)
    while bekleyen_bildirimi_gonder():
        pass
    assert not Bildirim.objects.filter(
        alici_eposta=komisyon.email, durum=Bildirim.Durum.GONDERILDI
    ).exists()


# --- Ö9 (K-39): komisyon yarıda kalan başvuruyu gerekçeyle kapatır --------------------------


def _kapat(client: Client, kayit: Basvuru, gerekce: str = "Uzun süredir işlem yok."):
    return client.post(
        reverse("komisyon_basvuru_ayrinti", args=[kayit.pk]),
        {"islem": "kapat", "gerekce": gerekce},
    )


@pytest.mark.parametrize("durum", [D.TASLAK, D.DUZELTME_BEKLIYOR, D.DEFTER_DUZELTME])
def test_komisyon_gerekceyle_kapatir_ogrenciye_eposta(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, durum: str
) -> None:
    kayit = _kayit(ogrenci, durum)
    client.force_login(komisyon)
    assert "Başvuruyu kapat" in client.get(
        reverse("komisyon_basvuru_ayrinti", args=[kayit.pk])
    ).text
    assert _kapat(client, kayit, "  ").status_code == 400
    assert _kapat(client, kayit).status_code == 302
    kayit.refresh_from_db()
    assert kayit.durum == D.IPTAL and kayit.ret_gerekcesi == "Uzun süredir işlem yok."
    eposta = Bildirim.objects.get(basvuru=kayit, alici_eposta=ogrenci.email)
    assert eposta.hedef_durum == D.IPTAL and "Uzun süredir işlem yok." in eposta.metin
    client.force_login(ogrenci)
    sayfa = client.get(reverse("basvuru_ayrinti", args=[kayit.pk])).text
    assert "iptal edildi" in sayfa and "Uzun süredir işlem yok." in sayfa


@pytest.mark.parametrize("durum", [D.INCELEMEDE, D.ONAYLANDI, D.STAJDA, D.TAMAMLANDI])
def test_kapatma_yalniz_yarida_kalan_durumlarda(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, durum: str
) -> None:
    kayit = _kayit(ogrenci, durum)
    client.force_login(komisyon)
    assert _kapat(client, kayit).status_code == 409
    client.force_login(ogrenci)
    assert _kapat(client, kayit).status_code == 403


def test_buroya_gitmis_basvuru_kapatilinca_buro_bilgilenir(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, settings
) -> None:
    settings.BURO_EPOSTA = "buro@balikesir.edu.tr"
    kayit = _kayit(ogrenci, D.BUROYA_GONDERILDI)
    kayit.degisiklik_kabul(komisyon)
    kayit.save(update_fields=["durum"])
    client.force_login(komisyon)
    assert _kapat(client, kayit).status_code == 302
    buro = Bildirim.objects.get(alici_eposta="buro@balikesir.edu.tr")
    assert "iptal edildi; SGK girişi yapılmamalı" in buro.metin


# --- H1 (K-39): düzeltmede form değişmediyse eski imzalı nüsha geçerli ----------------------


def test_duzeltmede_degismeyen_form_eski_nushayla_degisen_yeni_nushayla(
    client: Client, basvuru: Basvuru, komisyon: Kullanici  # noqa: F811
) -> None:
    _ek1_kaydet(client, basvuru, {})
    _komisyona_gonder(client, basvuru)
    basvuru.duzeltme_iste(komisyon, not_metni="Ders programını da ekleyin.")
    basvuru.save(update_fields=["durum"])
    imzali = basvuru.belgeler.get(tur=Belge.Tur.EK1_IMZALI, etkin=True)
    sayfa = client.get(reverse("basvurularim")).text
    assert "Yeniden gönder" in sayfa and 'value="EK1_IMZALI"' not in sayfa
    assert "EK-1&#x27;i indir" in sayfa  # İnceleme K8: düzeltmede de indirilebilir
    gonder = reverse("basvuru_gonder", args=[basvuru.pk])
    assert client.post(gonder, {"aydinlatma_okundu": "on"}).status_code == 302
    basvuru.refresh_from_db()
    assert basvuru.durum == D.INCELEMEDE
    assert basvuru.belgeler.get(tur=Belge.Tur.EK1_IMZALI, etkin=True) == imzali
    # Komisyon yeniden düzeltme ister; öğrenci bu kez firma adını değiştirir.
    basvuru.duzeltme_iste(komisyon, not_metni="Firma adı yanlış.")
    basvuru.save(update_fields=["durum"])
    _ek1_kaydet(client, basvuru, {"firma_adi": "Doğru Firma"})
    assert not basvuru.belgeler.filter(tur=Belge.Tur.EK1_IMZALI, etkin=True).exists()
    assert client.post(gonder, {"aydinlatma_okundu": "on"}).status_code == 400
    assert 'value="EK1_IMZALI"' in client.get(reverse("basvurularim")).text


# --- H2: onaylanmış başvuru değişiklik kabulünden sonra geri çekilemez ----------------------


def test_onaylanmis_basvuru_degisiklikten_sonra_geri_cekilemez(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    kayit = _kayit(ogrenci, D.INCELEMEDE)
    kayit.onayla(komisyon)
    kayit.save(update_fields=["durum"])
    kayit.buroya_gonder(komisyon)
    kayit.save(update_fields=["durum"])
    kayit.degisiklik_kabul(komisyon)
    kayit.save(update_fields=["durum"])
    client.force_login(ogrenci)
    assert "Başvuruyu geri çek" not in client.get(reverse("basvurularim")).text
    assert client.post(reverse("basvuru_geri_cek", args=[kayit.pk])).status_code == 403
    kayit.refresh_from_db()
    assert kayit.durum == D.DUZELTME_BEKLIYOR


# --- K1: aktarılan başvuruda Staj I günü değişmez ------------------------------------------


@pytest.mark.parametrize(("durum", "kod"), [(D.TAMAMLANDI, 302), (D.AKTARILDI, 409)])
def test_staj1_gunu_aktarimdan_sonra_degismez(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, durum: str, kod: int
) -> None:
    kayit = _kayit(
        ogrenci, durum, staj_turu=Basvuru.StajTuru.ZORUNLU_2, eski_staj1=True, eski_staj1_gun=20
    )
    client.force_login(komisyon)
    yanit = client.post(reverse("eski_staj1_gun", args=[kayit.pk]), {"eski_staj1_gun": "5"})
    assert yanit.status_code == kod
    kayit.refresh_from_db()
    assert kayit.eski_staj1_gun == (5 if kod == 302 else 20)


# --- K2: başlangıcı geçmiş stajda kabul belgesi stajı hemen başlatır ------------------------


@pytest.mark.parametrize(("gun", "beklenen"), [(0, D.STAJDA), (3, D.KABUL_BELGESI_YUKLENDI)])
def test_kabul_belgesi_gec_yuklenince_staj_hemen_baslar(
    client: Client, ogrenci: Kullanici, gun: int, beklenen: str
) -> None:
    kayit = _kayit(ogrenci, D.BUROYA_GONDERILDI)
    Basvuru.objects.filter(pk=kayit.pk).update(
        baslangic_tarihi=timezone.localdate() + timedelta(days=gun)
    )
    client.force_login(ogrenci)
    yanit = client.post(reverse("belge_yukle", args=[kayit.pk]), {
        "tur": Belge.Tur.KABUL_BELGESI, "dosya": SimpleUploadedFile("kabul.pdf", PDF),
    })
    assert yanit.status_code == 302
    kayit.refresh_from_db()
    assert kayit.durum == beklenen


# --- K3: girişten sonra e-postadaki bağlantıya gidilir -------------------------------------


def test_giris_sonrasi_next_adresine_gider(client: Client) -> None:
    Kullanici.objects.create_user("o@ornek.test", "Sifre-123456!")
    veri = {"username": "o@ornek.test", "password": "Sifre-123456!"}
    hedef = reverse("sorularim")
    yanit = client.post(reverse("giris") + f"?next={hedef}", veri)
    assert yanit.url == hedef
    client.logout()
    yanit = client.post(reverse("giris") + "?next=https://kotu.example/", veri)
    assert yanit.url == reverse("basvurularim")


# --- Ö5: öğrenci sorusu SSS'ye ancak komisyonun yazdığı, maskeli soruyla girer ------------


def test_sss_ham_soruyu_yayimlamaz_ad_ve_numara_maskelenir(
    client: Client, komisyon: Kullanici
) -> None:
    from basvurular.models import BotSorusu

    soran = Kullanici.objects.create_user("a@ornek.test", first_name="Ayşe", last_name="Kaya")
    baska = Kullanici.objects.create_user("b@ornek.test")
    soru = BotSorusu.objects.create(
        soran=soran, soru="Ben Ayşe Kaya, babamın şirketinde staj yapabilir miyim?",
        yanit="Ayşe Hanım, aile şirketinde staj yapılabilir. [1]", kaynaklar=["x"],
    )
    adres = reverse("soru_islem", args=[soru.pk])
    client.force_login(komisyon)
    kutu = client.get(reverse("komisyon_sorulari")).context["bekleyenler"][0][1]["sss"]
    assert kutu.initial is False
    # Kutu işaretli ama SSS sorusu yok: yayımlanmaz.
    client.post(adres, {f"s{soru.pk}-islem": "onayla", f"s{soru.pk}-sss": "on"})
    soru.refresh_from_db()
    assert soru.durum == BotSorusu.Durum.BEKLIYOR and not soru.sss
    client.post(adres, {
        f"s{soru.pk}-islem": "onayla", f"s{soru.pk}-sss": "on",
        f"s{soru.pk}-sss_soru": "KAYA ailesinin şirketinde staj olur mu? 05321234567",
    })
    soru.refresh_from_db()
    assert soru.sss and soru.sss_soru == "[ad gizlendi] ailesinin şirketinde staj olur mu? " \
        "[numara gizlendi]"
    client.force_login(baska)
    sss = client.get(reverse("sss")).text
    assert "Ayşe" not in sss and "Kaya" not in sss and "[1]" not in sss
    assert "aile şirketinde staj yapılabilir" in sss


# --- K6: içerik güvenliği politikası -------------------------------------------------------


def test_csp_basligi(client: Client) -> None:
    politika = client.get(reverse("giris")).headers["Content-Security-Policy"]
    assert "default-src 'self'" in politika and "object-src 'none'" in politika


def test_bilgi_yaz_basvuru_gunleri_takvimden() -> None:
    """W-41 E3: başvuru günleri akademik takvimden; girilmemiş yıl için komisyon duyurur."""
    from basvurular.bilgi import _yaz_staji

    assert _yaz_staji(date(2027, 3, 1))["kapanis"] == date(2027, 7, 15)
    assert _yaz_staji(date(2026, 12, 31))["acilis"] == date(2027, 6, 1)
    assert _yaz_staji(date(2026, 3, 1))["acilis"] is None
    sonraki = _yaz_staji(date(2027, 7, 16))
    assert sonraki["yil"] == 2028 and sonraki["acilis"] is None


def test_bot_kaynagi_yalniz_bilgi_klasoru_readme_haric(settings) -> None:
    """W-41 Y9/H3: iç analiz belgeleri ve klasör README'si bot dizinine girmez."""
    from basvurular.bot_dizini import _bilgi_dosyalari

    assert settings.BOT_BILGI_DOSYALARI == (settings.BASE_DIR / "bilgi",)
    adlar = {yol.name for yol in _bilgi_dosyalari()}
    assert "staj_kurallari.md" in adlar
    assert not adlar & {"README.md", "diger_belgeler_analizi.md", "ek1_denetim_kurallari.md"}


def test_kapali_basvuruda_suren_adim_yok_taslakta_gonderim_adi() -> None:
    """W-41 UX2/UX3: ret/iptalde "şimdi" adımı yok; ilk adım "EK-1 gönderimi" (dönemde EK-1A)."""
    from basvurular.templatetags.arayuz import adimlar

    ret = adimlar(Basvuru(durum=Basvuru.Durum.REDDEDILDI))
    assert ret["kapali"] and all(a["hal"] != "simdi" for a in ret["liste"])
    taslak = adimlar(Basvuru(durum=Basvuru.Durum.TASLAK))
    assert taslak["liste"][0] == {
        "ad": "EK-1 gönderimi", "hal": "simdi", "aciklama": taslak["liste"][0]["aciklama"]
    }
    donem = adimlar(Basvuru(durum=Basvuru.Durum.TASLAK, staj_turu=Basvuru.StajTuru.DONEM))
    assert donem["liste"][0]["ad"] == "EK-1A gönderimi"


def test_giris_ve_sifre_yenilemede_sifre_denir(client: Client) -> None:
    """W-41 UX4: giriş ve şifre yenilemede "Parola" değil "Şifre"."""
    sayfa = client.get(reverse("giris")).content.decode()
    assert "Şifre" in sayfa and "Parola" not in sayfa
    yanit = client.post(reverse("giris"), {"username": "yok@ornek.test", "password": "x"})
    assert "E-posta adresi ya da şifre yanlış." in yanit.content.decode()
    from basvurular.forms import YeniSifreFormu

    form = YeniSifreFormu(None)
    assert [f.label for f in form.fields.values()] == ["Yeni şifre", "Yeni şifre (tekrar)"]


def test_rakam_seridi_payi_taslak_disi_tum_basvurulara_gore(ogrenci: Kullanici) -> None:
    """W-41 K10: reddedilen başvuru şeritte yok ama paydada sayılır."""
    from basvurular.forms import KomisyonFiltreFormu
    from basvurular.komisyon import _durum_ozeti

    for durum in (Basvuru.Durum.INCELEMEDE, Basvuru.Durum.REDDEDILDI, Basvuru.Durum.TASLAK):
        Basvuru.objects.create(ogrenci=ogrenci, staj_turu=Basvuru.StajTuru.ZORUNLU_1, durum=durum)
    ozet = {s["durum"]: s for s in _durum_ozeti(KomisyonFiltreFormu({}))}
    assert ozet[Basvuru.Durum.INCELEMEDE]["pay"] == "50.0"


def test_takvim_biterken_ana_masada_uyari(client: Client, komisyon: Kullanici, monkeypatch) -> None:
    """W-41 K7: bilinen son staj günü 90 günden yakınsa komisyon ana masada görür."""
    from basvurular import komisyon as komisyon_modulu

    from staj_denetim.takvim import takvim_son_gunu

    client.force_login(komisyon)
    adres = reverse("ana_masa")
    assert "sonrasını içermiyor" not in client.get(adres).content.decode()
    monkeypatch.setattr(komisyon_modulu, "takvim_son_gunu", lambda: timezone.localdate())
    assert "sonrasını içermiyor" in client.get(adres).content.decode()
    assert takvim_son_gunu() >= date(2027, 6, 18)


def test_yonetimde_basvuru_tarih_ve_firmasi_salt_okunur() -> None:
    """W-41 M1: tarih ve firma yönetimden EK-1'den ayrı düzenlenemez."""
    from basvurular.admin import BasvuruAdmin

    assert {"baslangic_tarihi", "bitis_tarihi", "firma_adi"} <= set(BasvuruAdmin.readonly_fields)


# --- K-39 eki (1): imza/kaşe reddedilen nüsha form değişmese de yenilenir -------------------


def test_kase_reddedilince_eski_nushayla_yeniden_gonderilemez(
    client: Client, basvuru: Basvuru, ogrenci: Kullanici, komisyon: Kullanici  # noqa: F811
) -> None:
    from test_basvuru_belgeleri import _yukle

    _ek1_kaydet(client, basvuru, {})
    _komisyona_gonder(client, basvuru)
    client.force_login(komisyon)
    adres = reverse("komisyon_basvuru_ayrinti", args=[basvuru.pk])
    surum = client.get(adres).context["form"]["surum"].value()
    uygun = dict.fromkeys(
        ("yetkili_imzasi", "onay_tarihi", "ogrenci_imzasi", "ayni_nusha"), "UYGUN"
    )
    veri = uygun | {"firma_kasesi": "UYGUN_DEGIL", "surum": surum, "islem": "duzeltme_iste"}
    veri["duzeltme_notu"] = "Firma kaşesi okunmuyor, yeniden yükleyin."
    assert client.post(adres, veri).status_code == 302

    client.force_login(ogrenci)
    sayfa = client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).text
    assert "Yeniden gönder" not in sayfa and 'value="EK1_IMZALI"' in sayfa
    gonder = reverse("basvuru_gonder", args=[basvuru.pk])
    assert client.post(gonder, {"aydinlatma_okundu": "on"}).status_code == 400
    # Reddedilen dosyanın aynısı geri yüklenemez; yenisi kabul edilir.
    assert _yukle(client, basvuru, Belge.Tur.EK1_IMZALI, "a.pdf", PDF).status_code == 400
    assert _yukle(client, basvuru, Belge.Tur.EK1_IMZALI, "b.pdf", PDF + b"\n%2").status_code == 302
    assert client.post(gonder, {"aydinlatma_okundu": "on"}).status_code == 302


# --- K-39 eki (2): yaz başvurusu son günü; (3) yalnız stajı kalmış beyanı -------------------


def _bugun(monkeypatch: pytest.MonkeyPatch, gun: date) -> None:
    asil = timezone.localdate
    monkeypatch.setattr(
        timezone, "localdate", lambda value=None, tz=None: gun if value is None else asil(value)
    )


def _yaz_2027(bas: date) -> dict[str, str]:
    from staj_denetim.takvim import is_gunleri

    son = is_gunleri(bas, bas + timedelta(days=60), False)[19]
    return {"baslangic": bas.isoformat(), "bitis": son.isoformat()}


def test_yaz_basvurusu_son_gunden_sonra_olusturulamaz(
    client: Client, basvuru: Basvuru, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    from test_ek1_formu import _GIRDI

    adres = reverse("ek1_formu", args=[basvuru.pk])
    girdi = _GIRDI | _yaz_2027(date(2027, 7, 26)) | {"islem": "olustur"}
    _bugun(monkeypatch, date(2027, 7, 16))
    yanit = client.post(adres, girdi)
    assert yanit.status_code == 200 and "15.07.2027 günü kapandı" in yanit.text
    _bugun(monkeypatch, date(2027, 7, 15))
    assert client.post(adres, girdi).status_code == 302


def test_yalniz_staji_kalan_takvim_disinda_transkriptle_basvurur(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, settings, tmp_path, monkeypatch
) -> None:
    from unittest.mock import Mock

    from basvurular import denetim
    from django.core.management import call_command
    from test_basvuru_belgeleri import _yukle
    from test_ek1_formu import _GIRDI

    settings.MEDIA_ROOT = tmp_path
    monkeypatch.setattr(denetim, "pdf_donustur", Mock(return_value=PDF))
    client.force_login(ogrenci)
    # Mart yaz stajı penceresinde değil; beyan olmadan madde 26 engeller.
    tarih = _yaz_2027(date(2027, 3, 1))
    client.post(reverse("basvuru_yeni"), {"staj_turu": Basvuru.StajTuru.ZORUNLU_1})
    beyansiz = Basvuru.objects.get()
    yanit = client.post(
        reverse("ek1_formu", args=[beyansiz.pk]), _GIRDI | tarih | {"islem": "olustur"}
    )
    assert yanit.status_code == 200 and "Madde 26" in yanit.text
    client.post(
        reverse("basvuru_yeni"),
        {"staj_turu": Basvuru.StajTuru.ZORUNLU_2, "yalniz_staj_kaldi": "on"},
    )
    kayit = Basvuru.objects.get(yalniz_staj_kaldi=True)
    adres = reverse("ek1_formu", args=[kayit.pk])
    assert client.post(adres, _GIRDI | tarih | {"islem": "olustur"}).status_code == 302
    call_command("denetim_iscisi", "--bir-kez")
    assert _yukle(client, kayit, Belge.Tur.EK1_IMZALI, "i.pdf", PDF).status_code == 302
    gonder = reverse("basvuru_gonder", args=[kayit.pk])
    yanit = client.post(gonder, {"aydinlatma_okundu": "on"})
    assert yanit.status_code == 400 and "transkriptini" in yanit.text
    assert _yukle(client, kayit, Belge.Tur.DERS_PROGRAMI, "t.pdf", PDF + b"\n%t").status_code == 302
    assert client.post(gonder, {"aydinlatma_okundu": "on"}).status_code == 302
    client.force_login(komisyon)
    sayfa = client.get(reverse("komisyon_basvuru_ayrinti", args=[kayit.pk])).text
    assert "Yalnız stajının kaldığını beyan etti" in sayfa and ">Transkript</a>" in sayfa


# --- İnceleme küçük bulguları ----------------------------------------------------------------


def test_defter_duzeltmede_kapatilinca_buro_staj_yapildi_metniyle_bilgilenir_isler_durur(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, settings
) -> None:
    """K1/K2: defteri düzeltmede kapatılan staj büroya ayrı metinle gider; üretim işleri iptal."""
    from basvurular.models import DenetimIsi

    settings.BURO_EPOSTA = "buro@balikesir.edu.tr"
    kayit = _kayit(ogrenci, D.BUROYA_GONDERILDI)
    Basvuru.objects.filter(pk=kayit.pk).update(durum=D.DEFTER_DUZELTME)
    is1 = DenetimIsi.objects.create(basvuru=kayit, tur=DenetimIsi.Tur.EK1_URETIM)
    is2 = DenetimIsi.objects.create(basvuru=kayit, tur=DenetimIsi.Tur.EK2_URETIM)
    client.force_login(komisyon)
    assert _kapat(client, kayit).status_code == 302
    buro = Bildirim.objects.get(alici_eposta="buro@balikesir.edu.tr")
    assert "staj kabul edilmedi" in buro.metin and "SGK girişi yapılmamalı" not in buro.metin
    for is_ in (is1, is2):
        is_.refresh_from_db()
        assert is_.durum == DenetimIsi.Durum.IPTAL


def test_buro_excelinde_rapor_gunleri_dusulur(ogrenci: Kullanici) -> None:
    """K3 (K-39): büroya giden Excel'de de kabul edilen gün = iş günü − onaylı rapor."""
    from basvurular import buro

    kayit = _kayit(ogrenci, D.ONAYLANDI)
    _ek1(kayit)
    Talep.objects.create(
        basvuru=kayit, tur=Talep.Tur.RAPOR, durum=Talep.Durum.KABUL,
        rapor_baslangic=date(2026, 7, 20), rapor_bitis=date(2026, 7, 24),
    )
    satir = next(buro._excel_satirlari([Basvuru.objects.get(pk=kayit.pk)]))
    assert satir[10] == 19 - 5


def test_onay_durum_epostasi_metninde_islak_imza_hatirlatmasi(ogrenci: Kullanici) -> None:
    """K4: hatırlatma gerçekten oluşturulan e-postaya girer (bağlantı sınaması)."""
    from basvurular.bildirimler import bildirimleri_olustur

    kayit = _kayit(ogrenci, D.ONAYLANDI)
    bildirimleri_olustur(kayit.pk, ogrenci.pk, D.INCELEMEDE, D.ONAYLANDI, "", "default")
    assert "sekreterliğine" in Bildirim.objects.get(basvuru=kayit).metin


def test_gonderilemeyen_hesap_epostasinin_baglantisi_silinir(
    ogrenci: Kullanici, monkeypatch
) -> None:
    """K6: HATA'ya düşen hesap e-postasında belirteçli bağlantı kalmaz, yeniden kuyruğa alınmaz."""
    from basvurular import bildirimler

    def bozuk(_bildirim: Bildirim) -> int:
        raise RuntimeError("smtp yok")

    monkeypatch.setattr(bildirimler, "_epostayi_gonder", bozuk)
    hesap = Bildirim.objects.create(
        alici_eposta="a@ogr.balikesir.edu.tr", konu="k", metin="https://x/sifre/belirtec",
        hesap_epostasi=True,
    )
    diger = Bildirim.objects.create(
        basvuru=_kayit(ogrenci, D.TASLAK), alici_eposta="b@ogr.balikesir.edu.tr", konu="k",
        metin="m",
    )
    while bekleyen_bildirimi_gonder():
        pass
    hesap.refresh_from_db()
    diger.refresh_from_db()
    assert hesap.durum == diger.durum == Bildirim.Durum.HATA
    assert hesap.metin == "" and diger.metin == "m"
    sayi, _ = bildirimler.hatali_bildirimleri_yeniden_kuyruga_al(Bildirim.objects.all())
    assert sayi == 1
