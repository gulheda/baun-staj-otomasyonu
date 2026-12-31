"""W-39 (K-38): komisyonun "bildirilir" dediği işleyişlerin sistem adımları."""

from datetime import date
from pathlib import Path

import pytest
from basvurular.models import (
    Basvuru,
    Belge,
    Bildirim,
    DenetimIsi,
    Ek1Formu,
    GonderimPaketi,
    HocaKontrolu,
    Kullanici,
    Talep,
)
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import Client
from django.urls import reverse
from test_basvuru_belgeleri import PDF, _yukle
from test_donem_staji import _DONEM, _adres
from test_donem_staji import donem as donem  # noqa: F401  (fikstür)
from test_ek1_formu import _GIRDI
from test_ek1_formu import basvuru as basvuru  # noqa: F401  (fikstür)
from test_ek2_formu import _ek1_kaydet, _komisyona_gonder

pytestmark = pytest.mark.django_db
D = Basvuru.Durum


@pytest.fixture(autouse=True)
def medya(settings, tmp_path: Path) -> None:
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture
def baska(db) -> Kullanici:
    return Kullanici.objects.create_user("baska@ornek.test")


def _kayit(ogrenci: Kullanici, durum: str, **ek: object) -> Basvuru:
    # 13.07–07.08.2026: 15 Temmuz (bayram) ve pazarlar sayılmaz.
    return Basvuru.objects.create(
        ogrenci=ogrenci, durum=durum, staj_turu=ek.pop("staj_turu", Basvuru.StajTuru.ZORUNLU_1),
        firma_adi="Örnek Firma", baslangic_tarihi=date(2026, 7, 13),
        bitis_tarihi=date(2026, 8, 7), **ek,
    )


def _dosya(ad: str = "belge.pdf") -> SimpleUploadedFile:
    return SimpleUploadedFile(ad, PDF)


# 1. Pazartesi dışı başlangıç gerekçesi


def test_pazartesi_disi_baslangic_gerekce_ister(
    client: Client, basvuru: Basvuru, komisyon: Kullanici, baska: Kullanici
) -> None:
    adres = reverse("ek1_formu", args=[basvuru.pk])
    sali = _GIRDI | {"baslangic": "2026-08-04", "bitis": "2026-08-31"}
    yanit = client.post(adres, sali)
    assert "baslangic_gerekcesi" in yanit.context["form"].errors
    client.post(adres, sali | {"baslangic_gerekcesi": "İşyeri pazartesi kapalı."})
    assert Ek1Formu.objects.get(basvuru=basvuru).baslangic_gerekcesi == "İşyeri pazartesi kapalı."
    # Pazartesi başlangıçta gerekçe tutulmaz.
    client.post(adres, _GIRDI | {"baslangic_gerekcesi": "eski"})
    assert Ek1Formu.objects.get(basvuru=basvuru).baslangic_gerekcesi == ""
    _ek1_kaydet(client, basvuru, {"baslangic": "2026-08-04", "bitis": "2026-08-31",
                                  "baslangic_gerekcesi": "İşyeri pazartesi kapalı."})
    _komisyona_gonder(client, basvuru)
    client.force_login(komisyon)
    sayfa = client.get(reverse("komisyon_basvuru_ayrinti", args=[basvuru.pk])).content.decode()
    assert "Pazartesi dışı başlangıç: İşyeri pazartesi kapalı." in sayfa
    # Gönderilmiş başvurunun formu öğrencice değiştirilemez; başkası hiç göremez.
    client.force_login(basvuru.ogrenci)
    assert client.post(adres, sali).status_code == 403
    client.force_login(baska)
    assert client.get(adres).status_code == 404


# 2. Geri çekme


@pytest.mark.parametrize("durum", [D.ON_KONTROLDE, D.DUZELTME_BEKLIYOR, D.INCELEMEDE])
def test_geri_cekme_incelemeden_once(client: Client, ogrenci: Kullanici, durum: str) -> None:
    kayit = _kayit(ogrenci, durum)
    client.force_login(ogrenci)
    assert "Başvuruyu geri çek" in client.get(
        reverse("basvuru_ayrinti", args=[kayit.pk])
    ).content.decode()
    assert client.post(reverse("basvuru_geri_cek", args=[kayit.pk])).status_code == 302
    kayit.refresh_from_db()
    assert kayit.durum == D.TASLAK and kayit.ogrenci_duzenleyebilir
    assert kayit.history.first().history_change_reason == f"{durum} → TASLAK"


@pytest.mark.parametrize("durum", [D.INCELEMEDE, D.ONAYLANDI, D.REDDEDILDI, D.IPTAL])
def test_geri_cekme_incelemeye_alindiktan_sonra_yok(
    client: Client, ogrenci: Kullanici, baska: Kullanici, komisyon: Kullanici, durum: str
) -> None:
    kayit = _kayit(ogrenci, durum)
    if durum == D.INCELEMEDE:
        # Komisyon bu tur için kontrol kaydetti: inceleme başladı.
        HocaKontrolu.objects.create(
            basvuru=kayit, inceleme_id=kayit.guncel_inceleme_id(), yapan=komisyon
        )
    client.force_login(ogrenci)
    assert "geri çek" not in client.get(
        reverse("basvuru_ayrinti", args=[kayit.pk])
    ).content.decode()
    assert client.post(reverse("basvuru_geri_cek", args=[kayit.pk])).status_code == 403
    client.force_login(baska)
    assert client.post(reverse("basvuru_geri_cek", args=[kayit.pk])).status_code == 404
    kayit.refresh_from_db()
    assert kayit.durum == durum


def test_geri_cekilen_basvuru_yeniden_gonderilir(client: Client, basvuru: Basvuru) -> None:
    _ek1_kaydet(client, basvuru, {})
    _komisyona_gonder(client, basvuru)
    Basvuru.objects.filter(pk=basvuru.pk).update(durum=D.DUZELTME_BEKLIYOR)
    assert client.post(reverse("basvuru_geri_cek", args=[basvuru.pk])).status_code == 302
    basvuru.refresh_from_db()
    assert basvuru.durum == D.TASLAK
    yanit = client.post(reverse("basvuru_gonder", args=[basvuru.pk]), {"aydinlatma_okundu": "on"})
    assert yanit.status_code == 302
    basvuru.refresh_from_db()
    assert basvuru.durum == D.INCELEMEDE


# 3. Ret


def _reddet(client: Client, kayit: Basvuru, notu: str) -> object:
    surum = f"{kayit.guncel_inceleme_id()}:0:0:0"
    return client.post(
        reverse("komisyon_basvuru_ayrinti", args=[kayit.pk]),
        {"islem": "reddet", "surum": surum, "duzeltme_notu": notu},
    )


def test_ret_gerekcesi_eposta_ve_yeni_basvuru(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, baska: Kullanici
) -> None:
    kayit = _kayit(ogrenci, D.INCELEMEDE)
    client.force_login(komisyon)
    assert _reddet(client, kayit, "kısa").status_code == 400
    gerekce = "İşyerinde bilgisayar mühendisi yok."
    assert _reddet(client, kayit, gerekce).status_code == 302
    kayit.refresh_from_db()
    assert kayit.durum == D.REDDEDILDI and kayit.ret_gerekcesi == gerekce
    eposta = Bildirim.objects.get(basvuru=kayit, hedef_durum=D.REDDEDILDI)
    assert eposta.alici_eposta == ogrenci.email and gerekce in eposta.metin
    assert "Gerekçe:" in eposta.metin
    assert _reddet(client, kayit, gerekce).status_code == 409  # artık incelemede değil
    client.force_login(ogrenci)
    sayfa = client.get(reverse("basvuru_ayrinti", args=[kayit.pk])).content.decode()
    assert gerekce in sayfa and reverse("basvuru_yeni") in sayfa
    client.post(reverse("basvuru_yeni"), {"staj_turu": Basvuru.StajTuru.ZORUNLU_1})
    assert ogrenci.basvurular.filter(staj_turu=Basvuru.StajTuru.ZORUNLU_1).count() == 2
    client.force_login(baska)
    assert client.get(reverse("basvuru_ayrinti", args=[kayit.pk])).status_code == 404


def test_ret_yalniz_komisyon_ve_incelemede(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    kayit = _kayit(ogrenci, D.INCELEMEDE)
    client.force_login(ogrenci)
    assert _reddet(client, kayit, "Öğrenci kendini reddedemez.").status_code == 403
    onayli = _kayit(ogrenci, D.ONAYLANDI)
    client.force_login(komisyon)
    adres = reverse("komisyon_basvuru_ayrinti", args=[onayli.pk])
    yanit = client.post(adres, {"islem": "reddet", "duzeltme_notu": "Onaylıyı reddetme denemesi"})
    assert yanit.status_code == 409


@pytest.mark.parametrize("durum", [D.REDDEDILDI, D.IPTAL])
def test_son_durumlarda_ogrenci_islemi_yok(
    client: Client, ogrenci: Kullanici, durum: str
) -> None:
    kayit = _kayit(ogrenci, durum, ek2_gerekli=True)
    client.force_login(ogrenci)
    for adres, veri in (
        ("belge_yukle", {"tur": Belge.Tur.EK1_IMZALI, "dosya": _dosya()}),
        ("belge_yukle", {"tur": Belge.Tur.KABUL_BELGESI, "dosya": _dosya()}),
        ("belge_yukle", {"tur": Belge.Tur.DEFTER, "dosya": _dosya()}),
        ("basvuru_gonder", {"aydinlatma_okundu": "on"}),
        ("basvuru_geri_cek", {}),
        ("talep_ac", {"tur": "IPTAL", "gerekce": "deneme"}),
        ("rapor_bildir", {}),
        ("ek2_formu", {}),
        ("basvuru_duzenle", {"staj_turu": "ZORUNLU_2"}),
    ):
        assert client.post(reverse(adres, args=[kayit.pk]), veri).status_code == 403, adres
    kayit.refresh_from_db()
    assert kayit.durum == durum and not kayit.belgeler.exists() and not kayit.talepler.exists()


# 4. Değişiklik ve iptal talebi


def _talep(client: Client, kayit: Basvuru, tur: str, **ek: object) -> object:
    return client.post(
        reverse("talep_ac", args=[kayit.pk]), {"tur": tur, "gerekce": "İşyeri yazısı ekte.", **ek}
    )


def test_tarih_talebi_kabulu_duzeltmeye_dondurur(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    Kullanici.objects.filter(pk=komisyon.pk).update(bildirim_al=True)
    kayit = _kayit(ogrenci, D.BUROYA_GONDERILDI)
    client.force_login(ogrenci)
    sayfa = client.get(reverse("talep_ac", args=[kayit.pk])).content.decode()
    assert "en az 5 gün önce" in sayfa and "mfstaj@balikesir.edu.tr" in sayfa
    assert _talep(client, kayit, "TARIH", dosya=_dosya("yazi.pdf")).status_code == 302
    talep = kayit.talepler.get()
    assert talep.durum == Talep.Durum.BEKLIYOR and talep.belge.tur == Belge.Tur.TALEP_BELGESI
    assert Bildirim.objects.filter(alici_eposta=komisyon.email, komisyon_bildirimi=True).exists()
    # Aynı anda tek açık talep.
    assert _talep(client, kayit, "IPTAL").status_code == 403
    client.force_login(komisyon)
    masa = client.get(reverse("ana_masa")).content.decode()
    assert "1 talep" in masa and reverse("komisyon_talepleri") in masa
    liste = client.get(reverse("komisyon_talepleri")).content.decode()
    assert reverse("komisyon_talep", args=[talep.pk]) in liste
    assert client.get(reverse("belge_indir", args=[talep.belge.pk])).status_code == 200
    adres = reverse("komisyon_talep", args=[talep.pk])
    assert client.post(adres, {"islem": "kabul"}).status_code == 302
    kayit.refresh_from_db()
    talep.refresh_from_db()
    assert talep.durum == Talep.Durum.KABUL and talep.karar_veren == komisyon
    assert kayit.durum == D.DUZELTME_BEKLIYOR and kayit.ogrenci_duzenleyebilir
    assert Bildirim.objects.filter(basvuru=kayit, hedef_durum=D.DUZELTME_BEKLIYOR).exists()
    assert talep.history.count() == 2
    assert client.post(adres, {"islem": "ret"}).status_code == 409  # karar verildi
    client.force_login(ogrenci)
    sayfa = client.get(reverse("basvuru_ayrinti", args=[kayit.pk])).content.decode()
    assert "Tarih değişikliği kabul edildi" in sayfa


def test_iptal_talebi_kabulu_ve_ret(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    kayit = _kayit(ogrenci, D.STAJDA)
    client.force_login(ogrenci)
    assert _talep(client, kayit, "ISYERI").status_code == 302
    client.force_login(komisyon)
    ilk = kayit.talepler.get()
    assert _karar(client, ilk, "ret", karar_notu="Gerekçe yetersiz").status_code == 302
    kayit.refresh_from_db()
    assert kayit.durum == D.STAJDA
    eposta = Bildirim.objects.get(basvuru=kayit, alici_eposta=ogrenci.email)
    assert "reddedildi" in eposta.konu and "Gerekçe yetersiz" in eposta.metin
    client.force_login(ogrenci)
    assert _talep(client, kayit, "IPTAL").status_code == 302
    client.force_login(komisyon)
    iptal = kayit.talepler.get(tur=Talep.Tur.IPTAL)
    assert _karar(client, iptal, "kabul").status_code == 302
    kayit.refresh_from_db()
    assert kayit.durum == D.IPTAL
    assert Bildirim.objects.filter(basvuru=kayit, hedef_durum=D.IPTAL).exists()


def test_talep_yetki_ve_durum(
    client: Client, ogrenci: Kullanici, baska: Kullanici, komisyon: Kullanici
) -> None:
    taslak = _kayit(ogrenci, D.INCELEMEDE)
    onayli = _kayit(ogrenci, D.ONAYLANDI)
    client.force_login(ogrenci)
    assert client.get(reverse("talep_ac", args=[taslak.pk])).status_code == 403
    assert _talep(client, onayli, "IPTAL", gerekce="").status_code == 400  # gerekçe zorunlu
    sahte = SimpleUploadedFile("a.pdf", b"x")
    assert _talep(client, onayli, "IPTAL", dosya=sahte).status_code == 400
    client.force_login(baska)
    assert _talep(client, onayli, "IPTAL").status_code == 404
    client.force_login(ogrenci)
    assert _talep(client, onayli, "IPTAL").status_code == 302
    talep = onayli.talepler.get()
    for adres in (reverse("komisyon_talepleri"), reverse("komisyon_talep", args=[talep.pk])):
        assert client.get(adres).status_code == 403
    assert _karar(client, talep, "kabul").status_code == 403
    client.force_login(komisyon)
    assert _karar(client, talep, "x").status_code == 400
    # Karar anında başvuru talep açılabilen durumda değilse geçiş yapılmaz.
    Basvuru.objects.filter(pk=onayli.pk).update(durum=D.TAMAMLANDI)
    assert _karar(client, talep, "kabul").status_code == 409
    talep.refresh_from_db()
    assert talep.durum == Talep.Durum.BEKLIYOR


def _karar(client: Client, talep: Talep, islem: str, **ek: str) -> object:
    return client.post(reverse("komisyon_talep", args=[talep.pk]), {"islem": islem, **ek})


# 5. Sağlık raporu


def test_rapor_gun_hesabi_pazar_bayram_cumartesi(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, baska: Kullanici
) -> None:
    kayit = _kayit(ogrenci, D.STAJDA)
    client.force_login(ogrenci)
    sayfa = client.get(reverse("rapor_bildir", args=[kayit.pk])).content.decode()
    assert "staj bürosuna da e-postayla" in sayfa
    adres = reverse("rapor_bildir", args=[kayit.pk])
    # 14–20 Temmuz: 15 Temmuz bayram, 18 cumartesi, 19 pazar → 4 iş günü.
    veri = {"rapor_baslangic": "2026-07-14", "rapor_bitis": "2026-07-20"}
    assert client.post(adres, veri).status_code == 400  # dosya zorunlu
    assert client.post(adres, veri | {"rapor_baslangic": "2026-09-01"}).status_code == 400
    assert client.post(adres, veri | {"dosya": _dosya("rapor.pdf")}).status_code == 302
    rapor = kayit.talepler.get(tur=Talep.Tur.RAPOR)
    assert rapor.gun_sayisi == 4 and kayit.tamamlanacak_gun == 0  # onaysız sayılmaz
    assert client.post(adres, veri | {"dosya": _dosya()}).status_code == 403  # tek açık rapor
    client.force_login(baska)
    assert client.get(adres).status_code == 404
    client.force_login(komisyon)
    assert "Staja denk gelen iş günü" in client.get(
        reverse("komisyon_talep", args=[rapor.pk])
    ).content.decode()
    assert _karar(client, rapor, "kabul").status_code == 302
    kayit.refresh_from_db()
    assert kayit.durum == D.STAJDA and kayit.tamamlanacak_gun == 4
    assert kayit.bitis_tarihi == date(2026, 8, 7)  # takvim kendiliğinden uzamaz
    assert "Tamamlanacak gün (rapor)" in client.get(
        reverse("komisyon_basvuru_ayrinti", args=[kayit.pk])
    ).content.decode()
    client.force_login(ogrenci)
    assert "Tamamlanacak gün: 4" in client.get(
        reverse("basvuru_ayrinti", args=[kayit.pk])
    ).content.decode()
    # Cumartesi beyanı varsa cumartesi de sayılır; staj dışı günler kırpılır.
    Ek1Formu.objects.create(
        basvuru=kayit, calisan_sayisi=5, muhendis_sayisi=1, cumartesi="E",
        baslangic=date(2026, 7, 13), bitis=date(2026, 7, 18),
    )
    kayit = Basvuru.objects.get(pk=kayit.pk)
    assert kayit.tamamlanacak_gun == 4  # 14, 16, 17, 18 (bitiş 18'inde)


@pytest.mark.parametrize("durum", [D.ONAYLANDI, D.DEFTER_YUKLENDI])
def test_rapor_yalniz_stajda(client: Client, ogrenci: Kullanici, durum: str) -> None:
    kayit = _kayit(ogrenci, durum)
    client.force_login(ogrenci)
    assert client.get(reverse("rapor_bildir", args=[kayit.pk])).status_code == 403


# 6. Eski Staj I beyanı


def test_eski_staj1_beyani_ve_gun(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    client.force_login(ogrenci)
    assert "Staj I&#x27;i bu sistemden önce yaptım" in client.get(
        reverse("basvuru_yeni")
    ).content.decode()
    client.post(reverse("basvuru_yeni"), {"staj_turu": "ZORUNLU_1", "eski_staj1": "on"})
    assert ogrenci.basvurular.get().eski_staj1 is False  # yalnız Yaz stajı 2
    # Staj I başvurusu olmayan öğrenci Staj II açabilir.
    client.post(reverse("basvuru_yeni"), {"staj_turu": "ZORUNLU_2", "eski_staj1": "on"})
    kayit = ogrenci.basvurular.get(staj_turu="ZORUNLU_2")
    assert kayit.eski_staj1 is True
    adres = reverse("eski_staj1_gun", args=[kayit.pk])
    assert client.post(adres, {"eski_staj1_gun": "20"}).status_code == 403
    client.force_login(komisyon)
    assert "Kabul edilen gün" in client.get(
        reverse("komisyon_basvuru_ayrinti", args=[kayit.pk])
    ).content.decode()
    assert client.post(adres, {"eski_staj1_gun": "25"}).status_code == 400
    assert client.post(adres, {"eski_staj1_gun": "18"}).status_code == 302
    kayit.refresh_from_db()
    assert kayit.eski_staj1_gun == 18 and kayit.history.first().eski_staj1_gun == 18
    diger = ogrenci.basvurular.get(staj_turu="ZORUNLU_1")
    assert client.post(
        reverse("eski_staj1_gun", args=[diger.pk]), {"eski_staj1_gun": "18"}
    ).status_code == 404


# 7. Dönem stajında ders programı


def test_donem_ders_programi_olmadan_gonderilemez(
    client: Client, donem: Basvuru, baska: Kullanici
) -> None:
    from django.core.management import call_command

    assert client.post(_adres(donem), _DONEM | {"islem": "olustur"}).status_code == 302
    call_command("denetim_iscisi", "--bir-kez")
    assert _yukle(client, donem, Belge.Tur.EK1_IMZALI, "imzali.pdf", PDF).status_code == 302
    sayfa = client.get(reverse("basvuru_ayrinti", args=[donem.pk])).content.decode()
    assert "Ders programını yükle" in sayfa
    gonder = reverse("basvuru_gonder", args=[donem.pk])
    yanit = client.post(gonder, {"aydinlatma_okundu": "on"})
    assert yanit.status_code == 400 and "Ders programını" in yanit.content.decode()
    donem.refresh_from_db()
    assert donem.durum == D.TASLAK
    client.force_login(baska)
    assert _yukle(client, donem, Belge.Tur.DERS_PROGRAMI, "ders.pdf", PDF).status_code == 404
    client.force_login(donem.ogrenci)
    assert _yukle(client, donem, Belge.Tur.DERS_PROGRAMI, "ders.txt", b"x").status_code == 400
    assert _yukle(client, donem, Belge.Tur.DERS_PROGRAMI, "ders.pdf", PDF).status_code == 302
    assert client.post(gonder, {"aydinlatma_okundu": "on"}).status_code == 302
    donem.refresh_from_db()
    assert donem.durum == D.INCELEMEDE
    ders = donem.belgeler.get(tur=Belge.Tur.DERS_PROGRAMI)
    assert not DenetimIsi.objects.filter(belge=ders).exists()  # K-31: modele gitmez


def test_yaz_stajinda_ders_programi_secenegi_yok(client: Client, basvuru: Basvuru) -> None:
    assert _yukle(client, basvuru, Belge.Tur.DERS_PROGRAMI, "ders.pdf", PDF).status_code == 400
    assert not basvuru.belgeler.exists()


# Düzeltme turu (W-39 inceleme bulguları)


def test_incelemede_geri_cekme_komisyonu_gormeden_ve_eposta_iptal(
    client: Client, basvuru: Basvuru, komisyon: Kullanici
) -> None:
    Kullanici.objects.filter(pk=komisyon.pk).update(bildirim_al=True)
    _ek1_kaydet(client, basvuru, {})
    _komisyona_gonder(client, basvuru)
    komisyona = Bildirim.objects.get(basvuru=basvuru, komisyon_bildirimi=True)
    # Komisyonun sayfayı yalnız açması inceleme sayılmaz.
    client.force_login(komisyon)
    assert client.get(reverse("komisyon_basvuru_ayrinti", args=[basvuru.pk])).status_code == 200
    client.force_login(basvuru.ogrenci)
    assert "Başvuruyu geri çek" in client.get(
        reverse("basvuru_ayrinti", args=[basvuru.pk])
    ).content.decode()
    assert client.post(reverse("basvuru_geri_cek", args=[basvuru.pk])).status_code == 302
    basvuru.refresh_from_db()
    komisyona.refresh_from_db()
    assert basvuru.durum == D.TASLAK and komisyona.durum == Bildirim.Durum.IPTAL
    # Eski komisyon sekmesindeki karar artık işlemez.
    client.force_login(komisyon)
    yanit = client.post(
        reverse("komisyon_basvuru_ayrinti", args=[basvuru.pk]),
        {"islem": "duzeltme_iste", "duzeltme_notu": "Geç kalan bir düzeltme notu"},
    )
    assert yanit.status_code == 409


def test_degisiklik_kabulu_eski_formu_dusurur_ve_buroya_bildirir(
    client: Client, basvuru: Basvuru, komisyon: Kullanici, settings
) -> None:
    settings.BURO_EPOSTA = "buro@balikesir.edu.tr"
    settings.BURO_IZINLI_ALAN_ADI = "balikesir.edu.tr"
    _ek1_kaydet(client, basvuru, {})
    _komisyona_gonder(client, basvuru)
    Basvuru.objects.filter(pk=basvuru.pk).update(durum=D.STAJDA)
    assert _yukle(client, basvuru, Belge.Tur.EK1_IMZALI, "x.pdf", PDF).status_code == 403
    assert _talep(client, basvuru, "ISYERI").status_code == 302
    client.force_login(komisyon)
    talep = basvuru.talepler.get()
    assert "Kabul edilirse büroya e-posta gider" in client.get(
        reverse("komisyon_talep", args=[talep.pk])
    ).content.decode()
    assert _karar(client, talep, "kabul").status_code == 302
    etkin = set(basvuru.belgeler.filter(etkin=True).values_list("tur", flat=True))
    assert not etkin & {Belge.Tur.EK1_URETILEN, Belge.Tur.EK1_IMZALI, Belge.Tur.KABUL_BELGESI}
    buro = Bildirim.objects.get(basvuru=basvuru, alici_eposta=settings.BURO_EPOSTA)
    assert "İşyeri değişikliği kabul edildi" in buro.metin and "T.C." not in buro.metin
    # Yeni form oluşturulup imzalanmadan yeniden gönderilemez.
    client.force_login(basvuru.ogrenci)
    yanit = client.post(reverse("basvuru_gonder", args=[basvuru.pk]), {"aydinlatma_okundu": "on"})
    assert yanit.status_code == 400
    basvuru.refresh_from_db()
    assert basvuru.durum == D.DUZELTME_BEKLIYOR
    _ek1_kaydet(client, basvuru, {"firma_adi": "Yeni Firma"})
    _komisyona_gonder(client, basvuru)


def test_iptal_buroya_bildirilir_adres_yoksa_yazilmaz(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, settings
) -> None:
    settings.BURO_EPOSTA = ""
    kayit = _kayit(ogrenci, D.STAJDA)
    client.force_login(ogrenci)
    rapor = reverse("rapor_bildir", args=[kayit.pk])
    veri = {"rapor_baslangic": "2026-07-14", "rapor_bitis": "2026-07-16", "dosya": _dosya()}
    assert client.post(rapor, veri).status_code == 302
    assert _talep(client, kayit, "IPTAL").status_code == 302
    client.force_login(komisyon)
    iptal = kayit.talepler.get(tur=Talep.Tur.IPTAL)
    assert "büroya ayrıca bildirin" in client.get(
        reverse("komisyon_talep", args=[iptal.pk])
    ).content.decode()
    assert _karar(client, iptal, "kabul").status_code == 302
    # Açık rapor da kapanır; iptal edilmiş başvuruda gün gösterilmez.
    assert kayit.talepler.get(tur=Talep.Tur.RAPOR).durum == Talep.Durum.RET
    assert not Talep.objects.filter(durum=Talep.Durum.BEKLIYOR).exists()
    assert not Bildirim.objects.filter(basvuru=kayit, konu__startswith="Staj iptal").exists()
    client.force_login(ogrenci)
    assert "Tamamlanacak gün" not in client.get(
        reverse("basvuru_ayrinti", args=[kayit.pk])
    ).content.decode()


def test_paketten_sonra_degisen_basvuru_paketi_elle_isaretlenemez(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, settings
) -> None:
    from test_buro import _ek1_formu, _indir, _sec

    settings.BURO_EPOSTA = ""
    kayit = _kayit(ogrenci, D.ONAYLANDI)
    _ek1_formu(kayit)
    client.force_login(komisyon)
    assert _sec(client, "excel", kayit).status_code == 302
    paket = GonderimPaketi.objects.get()
    _indir(client, paket)
    # Paketten sonra değişiklik kabul edildi ve başvuru yeniden onaylandı.
    kayit.degisiklik_kabul(komisyon)
    kayit.save(update_fields=["durum"])
    Basvuru.objects.filter(pk=kayit.pk).update(durum=D.ONAYLANDI)
    assert client.post(reverse("buro_elle_isaretle", args=[paket.pk])).status_code == 409
    paket.refresh_from_db()
    assert paket.durum == GonderimPaketi.Durum.HAZIR


def test_tarihsiz_basvuruda_rapor_karar_sayfasi_acilir(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    kayit = _kayit(ogrenci, D.STAJDA)
    talep = Talep.objects.create(
        basvuru=kayit, tur=Talep.Tur.RAPOR, rapor_baslangic=date(2026, 7, 14),
        rapor_bitis=date(2026, 7, 16),
    )
    Basvuru.objects.filter(pk=kayit.pk).update(baslangic_tarihi=None, bitis_tarihi=None)
    client.force_login(komisyon)
    yanit = client.get(reverse("komisyon_talep", args=[talep.pk]))
    assert yanit.status_code == 200 and yanit.context["talep"].gun_sayisi == 0


def test_saglik_raporu_yalniz_sahibi_ve_komisyon_acar(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, baska: Kullanici
) -> None:
    yonetici = Kullanici.objects.create_user("yonetici@ornek.test", rol=Kullanici.Rol.YONETICI)
    kayit = _kayit(ogrenci, D.STAJDA)
    client.force_login(ogrenci)
    veri = {"rapor_baslangic": "2026-07-14", "rapor_bitis": "2026-07-16", "dosya": _dosya()}
    assert client.post(reverse("rapor_bildir", args=[kayit.pk]), veri).status_code == 302
    assert _talep(client, kayit, "TARIH", dosya=_dosya("yazi.pdf")).status_code == 302
    rapor = kayit.talepler.get(tur=Talep.Tur.RAPOR)
    ek = kayit.talepler.get(tur=Talep.Tur.TARIH).belge
    for kim, raporu, eki in ((ogrenci, 200, 200), (komisyon, 200, 200), (yonetici, 404, 200),
                             (baska, 404, 404)):
        client.force_login(kim)
        assert client.get(reverse("belge_indir", args=[rapor.belge.pk])).status_code == raporu
        assert client.get(reverse("belge_indir", args=[ek.pk])).status_code == eki
    client.force_login(yonetici)
    assert _karar(client, rapor, "kabul").status_code == 403
    assert "Sağlık raporu özel nitelikli" in client.get(
        reverse("aydinlatma_metni")
    ).content.decode()


def test_eski_staj1_beyani_kalkinca_gun_duser(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    kayit = _kayit(ogrenci, D.TASLAK, staj_turu=Basvuru.StajTuru.ZORUNLU_2, eski_staj1=True,
                   eski_staj1_gun=18)
    client.force_login(ogrenci)
    client.post(reverse("basvuru_duzenle", args=[kayit.pk]), {"staj_turu": "ZORUNLU_2"})
    kayit.refresh_from_db()
    assert kayit.eski_staj1 is False and kayit.eski_staj1_gun is None
    kapali = _kayit(ogrenci, D.REDDEDILDI, staj_turu=Basvuru.StajTuru.ZORUNLU_2, eski_staj1=True)
    client.force_login(komisyon)
    yanit = client.post(reverse("eski_staj1_gun", args=[kapali.pk]), {"eski_staj1_gun": "10"})
    assert yanit.status_code == 409


def test_ayni_anda_iki_acik_talep_veritabaninda_engellenir(ogrenci: Kullanici) -> None:
    kayit = _kayit(ogrenci, D.STAJDA)
    Talep.objects.create(basvuru=kayit, tur=Talep.Tur.TARIH, gerekce="a")
    Talep.objects.create(basvuru=kayit, tur=Talep.Tur.RAPOR)  # ayrı kısıt
    for tur in (Talep.Tur.IPTAL, Talep.Tur.RAPOR):
        with pytest.raises(IntegrityError), transaction.atomic():
            Talep.objects.create(basvuru=kayit, tur=tur)
