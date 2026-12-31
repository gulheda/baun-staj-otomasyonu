from importlib import import_module
from io import BytesIO

import pytest
from basvurular import komisyon as komisyon_modulu
from basvurular import models, ogrenci_masa, views
from basvurular.management.commands.statik_tanitim import gizle
from basvurular.models import Basvuru, Belge, DenetimIsi, Ek2Formu, Kullanici
from django.apps import apps
from django.core.management import call_command
from django.db import connection
from django.test import Client
from django.urls import reverse
from docx import Document
from test_basvuru_belgeleri import BILGILER, EXCEL, PDF, _yukle
from test_ek1_formu import _GIRDI, _ONAY, _imzali_yukle
from test_ek1_formu import basvuru as basvuru  # noqa: F401  (fikstür)

pytestmark = pytest.mark.django_db
_KATKI = {"ucret": "E", "kamu_kurumu": "H", "devlet_katkisi": "E"}  # K-38: EK-2 gerekir
_EK2 = {
    "dogum_tarihi": "2004-05-17",
    "vergi_no": "472 001 2345",
    "vergi_dairesi": "Karesi",
    "sgk_sicil_no": "2.6201.01.01.0123456.034.10-99.000",
    "firma_adresi": "Örnek Mah. Deneme Sok. No: 1",
    "banka": "Örnek Bankası",
    "sube": "Merkez",
    "iban": "tr24 0012 3000 0000 0000 0045 67",
    "aylik_ucret": "9000.50",
}
_UYGUN = dict.fromkeys(
    ("firma_kasesi", "yetkili_imzasi", "onay_tarihi", "ogrenci_imzasi", "ayni_nusha"), "UYGUN"
)
# EK-2 gerekmeyen başvuruda görünmemesi gereken yeni öğeler.
_YENI_OGELER = (
    "EK-2 eksik", "EK-2 yüklendi", "Sırada EK-2", "EK-2 formu", "EK-2 kaşe", "EK-2 imza",
    "İmzalı EK-2", "ek2_",
)


@pytest.fixture
def engelli(monkeypatch: pytest.MonkeyPatch) -> None:
    """Eski K-35 kipi: EK-2 gönderimi ve onayı engeller (tek sabitle yeniden açılabilir)."""
    for modul in (models, views, komisyon_modulu, ogrenci_masa):
        monkeypatch.setattr(modul, "EK2_ENGELLER", True)


def _ek1_kaydet(client: Client, basvuru: Basvuru, ek: dict[str, str]) -> None:
    yanit = client.post(reverse("ek1_formu", args=[basvuru.pk]), _GIRDI | ek | {"islem": "olustur"})
    assert yanit.status_code == 302
    call_command("denetim_iscisi", "--bir-kez")
    basvuru.refresh_from_db()


def _komisyona_gonder(client: Client, basvuru: Basvuru) -> None:
    _imzali_yukle(client, basvuru)
    assert client.post(reverse("basvuru_gonder", args=[basvuru.pk]), _ONAY).status_code == 302
    basvuru.refresh_from_db()
    assert basvuru.durum == Basvuru.Durum.INCELEMEDE


def test_gereklilik_ek1_yanitlarindan_hesaplanir(client: Client, basvuru: Basvuru) -> None:
    adres = reverse("ek1_formu", args=[basvuru.pk])
    yanit = client.post(adres, _GIRDI | {"ucret": "E"})
    assert yanit.context["form"].errors.keys() == {"kamu_kurumu"}
    # K-38: kamu dışı ücretli stajda devlet katkısı sorusu da yanıtlanmalı.
    yanit = client.post(adres, _GIRDI | {"ucret": "E", "kamu_kurumu": "H"})
    assert yanit.context["form"].errors.keys() == {"devlet_katkisi"}
    for ek, beklenen in (
        (_KATKI, True),
        (_KATKI | {"devlet_katkisi": "H"}, False),
        (_KATKI | {"kamu_kurumu": "E"}, False),
        ({"ucret": "H", "kamu_kurumu": "H", "devlet_katkisi": "E"}, False),
        ({"ucret": "H"}, False),
        (_KATKI, True),
    ):
        assert client.post(adres, _GIRDI | ek).status_code == 200
        basvuru.refresh_from_db()
        assert basvuru.ek2_gerekli is beklenen


def test_kamu_ve_katki_yaniti_ek1_belgesini_dusurmez(client: Client, basvuru: Basvuru) -> None:
    _ek1_kaydet(client, basvuru, _KATKI)
    uretilen = basvuru.belgeler.get(tur=Belge.Tur.EK1_URETILEN, etkin=True)
    adres = reverse("ek1_formu", args=[basvuru.pk])
    assert client.post(adres, _GIRDI | _KATKI | {"kamu_kurumu": "E"}).status_code == 200
    uretilen.refresh_from_db()
    assert uretilen.etkin
    basvuru.refresh_from_db()
    assert not basvuru.ek2_gerekli


def test_ek2_gerekmeyen_basvuruda_yeni_oge_gorunmez(
    client: Client, basvuru: Basvuru, komisyon: Kullanici
) -> None:
    _ek1_kaydet(client, basvuru, {})
    assert not basvuru.ek2_gerekli
    assert client.get(reverse("ek2_formu", args=[basvuru.pk])).status_code == 404
    sayfalar = [client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).content.decode()]
    _komisyona_gonder(client, basvuru)
    sayfalar.append(client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).content.decode())
    client.force_login(komisyon)
    for adres in (reverse("komisyon_basvuru_ayrinti", args=[basvuru.pk]), reverse("komisyon")):
        sayfalar.append(client.get(adres).content.decode())
    for sayfa in sayfalar:
        assert not [oge for oge in _YENI_OGELER if oge in sayfa]
    assert 'title="EK-2 gerekli"' not in sayfalar[-1]


@pytest.mark.parametrize(
    ("alan", "deger", "parca"),
    [
        ("iban", "TR25 0012 3000 0000 0000 0045 67", "kontrol"),
        ("iban", "TR24 0012 3000", "26 karakter"),
        ("vergi_no", "4720012346", "geçersiz"),
        ("vergi_no", "10000000147", "11. hanesi"),
        ("sgk_sicil_no", "2620101010123456034109900", "26 rakam"),
        ("aylik_ucret", "0", "0.01"),
        ("aylik_ucret", "-5", "0.01"),
        ("aylik_ucret", "dokuz bin", "sayı"),
        ("banka", "", "zorunlu"),
    ],
)
def test_kesin_denetimler_alanin_yaninda(
    client: Client, basvuru: Basvuru, alan: str, deger: str, parca: str
) -> None:
    _ek1_kaydet(client, basvuru, _KATKI)
    yanit = client.post(reverse("ek2_formu", args=[basvuru.pk]), _EK2 | {alan: deger})
    assert yanit.status_code == 400
    hatalar = yanit.context["form"].errors
    assert list(hatalar) == [alan] and parca in str(hatalar[alan])
    assert not Ek2Formu.objects.exists()
    assert not DenetimIsi.objects.filter(tur=DenetimIsi.Tur.EK2_URETIM).exists()


@pytest.mark.usefixtures("engelli")
def test_ek2_uretimi_masa_ve_komisyon(
    client: Client, basvuru: Basvuru, komisyon: Kullanici, monkeypatch: pytest.MonkeyPatch
) -> None:
    yakalanan: list[bytes] = []
    monkeypatch.setattr(
        "basvurular.denetim.pdf_donustur", lambda docx: yakalanan.append(docx) or PDF
    )
    ayrinti = reverse("basvuru_ayrinti", args=[basvuru.pk])
    gonder = reverse("basvuru_gonder", args=[basvuru.pk])
    _ek1_kaydet(client, basvuru, _KATKI)
    masa = client.get(ayrinti).content.decode()
    assert "EK-2 eksik" in masa and reverse("ek2_formu", args=[basvuru.pk]) in masa

    # K-35: imzalı EK-1 yüklense de EK-2 olmadan gönderilemez; masa EK-2'yi ister.
    _imzali_yukle(client, basvuru)
    assert "Sırada" in client.get(ayrinti).content.decode()
    yanit = client.post(gonder, _ONAY)
    assert yanit.status_code == 400 and "EK-2 formunu doldurup" in yanit.content.decode()

    assert client.post(reverse("ek2_formu", args=[basvuru.pk]), _EK2).status_code == 302
    kayit = Ek2Formu.objects.get()
    assert kayit.iban == "TR240012300000000000004567" and kayit.vergi_no == "4720012345"
    assert kayit.sgk_sicil_no == "26201010101234560341099000"
    call_command("denetim_iscisi", "--bir-kez")
    uretilen = basvuru.belgeler.get(tur=Belge.Tur.EK2_URETILEN, etkin=True)
    assert uretilen.ozgun_ad == "EK-2.pdf"
    hucreler = {
        h.text for t in Document(BytesIO(yakalanan[-1])).tables for r in t.rows for h in r.cells
    }
    assert {"TR24 0012 3000 0000 0000 0045 67", "4720012345", ": Ayşe Yılmaz"} <= hucreler
    assert ": 17.05.2004" in hucreler
    assert "9.000,50 TL (aylık)" in hucreler and "03.08.2026 - 28.08.2026" in hucreler
    masa = client.get(ayrinti).content.decode()
    assert "imzalat ve yükle" in masa and 'value="EK2_PDF"' in masa
    assert reverse("belge_indir", args=[uretilen.pk]) in masa
    assert _yukle(client, basvuru, Belge.Tur.EK2_PDF, "ek2.pdf", PDF).status_code == 302
    assert "Başvurunu" in client.get(ayrinti).content.decode()
    assert client.post(gonder, _ONAY).status_code == 302

    client.force_login(komisyon)
    adres = reverse("komisyon_basvuru_ayrinti", args=[basvuru.pk])
    sayfa = client.get(adres).content.decode()
    assert "EK-2 kaşe" in sayfa and "EK-2 imza" in sayfa and "EK-2 eksik" not in sayfa
    assert "data-istege-bagli" not in sayfa
    assert "İmzalı EK-2" in sayfa and "Sistemin oluşturduğu EK-2" in sayfa
    assert 'title="EK-2 gerekli"' in client.get(reverse("komisyon")).content.decode()
    # EK-2 satırları işaretlenmeden onay yok.
    surum = client.get(adres).context["form"]["surum"].value()
    assert client.post(adres, _UYGUN | {"surum": surum, "islem": "onayla"}).status_code == 400
    tam = _UYGUN | {"ek2_kase": "UYGUN", "ek2_imza": "UYGUN", "surum": surum}
    assert client.post(adres, tam | {"islem": "onayla"}).status_code == 302
    basvuru.refresh_from_db()
    assert basvuru.durum == Basvuru.Durum.ONAYLANDI


@pytest.mark.usefixtures("engelli")
def test_komisyonda_ek2_eksikse_onay_409(
    client: Client, basvuru: Basvuru, komisyon: Kullanici
) -> None:
    _ek1_kaydet(client, basvuru, _KATKI)
    _imzali_yukle(client, basvuru)
    assert client.post(reverse("ek2_formu", args=[basvuru.pk]), _EK2).status_code == 302
    call_command("denetim_iscisi", "--bir-kez")
    assert _yukle(client, basvuru, Belge.Tur.EK2_PDF, "ek2.pdf", PDF).status_code == 302
    assert client.post(reverse("basvuru_gonder", args=[basvuru.pk]), _ONAY).status_code == 302
    basvuru.belgeler.filter(tur=Belge.Tur.EK2_PDF).update(etkin=False)
    client.force_login(komisyon)
    adres = reverse("komisyon_basvuru_ayrinti", args=[basvuru.pk])
    sayfa = client.get(adres).content.decode()
    assert "eksik: İmzalı EK-2" in sayfa and 'value="onayla"' not in sayfa
    tam = _UYGUN | {"ek2_kase": "UYGUN", "ek2_imza": "UYGUN"}
    surum = client.get(adres).context["form"]["surum"].value()
    assert client.post(adres, tam | {"surum": surum, "islem": "onayla"}).status_code == 409


def test_ek2_gerekli_olsa_da_onayi_engellemez(
    client: Client, basvuru: Basvuru, komisyon: Kullanici
) -> None:
    # K-38: EK-2 staj bitince dekontla e-postayla gider; gönderim ve hoca onayı beklemez.
    assert not models.EK2_ENGELLER
    _ek1_kaydet(client, basvuru, _KATKI)
    assert basvuru.ek2_gerekli
    _komisyona_gonder(client, basvuru)
    masa = client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).content.decode()
    assert "EK-2 eksik" not in masa and "mfstaj@balikesir.edu.tr" in masa
    client.force_login(komisyon)
    adres = reverse("komisyon_basvuru_ayrinti", args=[basvuru.pk])
    sayfa = client.get(adres).content.decode()
    assert "EK-2 eksik" not in sayfa and sayfa.count("data-istege-bagli") == 2
    surum = client.get(adres).context["form"]["surum"].value()
    assert client.post(adres, _UYGUN | {"surum": surum, "islem": "onayla"}).status_code == 302
    basvuru.refresh_from_db()
    assert basvuru.durum == Basvuru.Durum.ONAYLANDI
    # Onaydan sonra da öğrenci EK-2'yi doldurup oluşturabilir (K1).
    client.force_login(basvuru.ogrenci)
    ek2 = reverse("ek2_formu", args=[basvuru.pk])
    assert client.get(ek2).status_code == 200
    assert client.post(ek2, _EK2).status_code == 302
    # W-41 UX1: iş bitene kadar "hazırlanıyor" ve sayfa kendiliğinden yenilenir.
    masa = client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).content.decode()
    assert "EK-2 hazırlanıyor" in masa and 'http-equiv="refresh"' in masa
    call_command("denetim_iscisi", "--bir-kez")
    masa = client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).content.decode()
    assert 'http-equiv="refresh"' not in masa
    uretilen = basvuru.belgeler.get(tur=Belge.Tur.EK2_URETILEN, etkin=True)
    assert reverse("belge_indir", args=[uretilen.pk]) in masa and ek2 in masa


def test_ek2_formunda_eposta_bilgisi(client: Client, basvuru: Basvuru) -> None:
    _ek1_kaydet(client, basvuru, _KATKI)
    sayfa = client.get(reverse("ek2_formu", args=[basvuru.pk])).content.decode()
    assert "dekontuyla" in sayfa and "mailto:mfstaj@balikesir.edu.tr" in sayfa


def test_eski_ucretli_basvuruda_devlet_katkisi_sorulur(client: Client, basvuru: Basvuru) -> None:
    # K-38 öncesi kayıt: soru cevapsız, EK-2 gerekli sayılmaz; masada soru görünür.
    _ek1_kaydet(client, basvuru, _KATKI)
    basvuru.ek1_formu.__class__.objects.update(devlet_katkisi="")
    goc = import_module("basvurular.migrations.0017_devlet_katkisi")
    goc.ek2_sifirla(apps, None)
    basvuru.refresh_from_db()
    assert not basvuru.ek2_gerekli
    masa = client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).content.decode()
    assert "devletten isteyecek mi?" in masa
    assert reverse("devlet_katkisi", args=[basvuru.pk]) in masa
    # Taslakta soru yanıtlanmadan gönderilemez: form hatası olarak sorulur.
    _imzali_yukle(client, basvuru)
    yanit = client.post(reverse("basvuru_gonder", args=[basvuru.pk]), _ONAY)
    assert yanit.status_code == 400 and "formundaki hataları" in yanit.content.decode()


def test_gonderilmis_eski_basvuruda_devlet_katkisi_yanitlanir(
    client: Client, basvuru: Basvuru, komisyon: Kullanici
) -> None:
    # O3: EK-1 düzenlenemese de tek soru masada yanıtlanır; yüklenmiş EK-2 komisyonda kalır.
    _ek1_kaydet(client, basvuru, _KATKI)
    _komisyona_gonder_ek2li(client, basvuru)
    basvuru.ek1_formu.__class__.objects.update(devlet_katkisi="")
    import_module("basvurular.migrations.0017_devlet_katkisi").ek2_sifirla(apps, None)
    client.force_login(komisyon)
    sayfa = client.get(reverse("komisyon_basvuru_ayrinti", args=[basvuru.pk])).content.decode()
    assert "İmzalı EK-2" in sayfa
    client.force_login(basvuru.ogrenci)
    adres = reverse("devlet_katkisi", args=[basvuru.pk])
    assert adres in client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).content.decode()
    assert client.post(adres, {"devlet_katkisi": "X"}).status_code == 403
    assert client.post(adres, {"devlet_katkisi": "E"}).status_code == 302
    basvuru.refresh_from_db()
    assert basvuru.ek2_gerekli and basvuru.ek1_formu.devlet_katkisi == "E"
    assert basvuru.durum == Basvuru.Durum.INCELEMEDE
    assert client.post(adres, {"devlet_katkisi": "H"}).status_code == 403  # bir kez sorulur
    assert client.get(reverse("ek2_formu", args=[basvuru.pk])).status_code == 200


def test_ek1_degisince_ek2_yeniden_olusturulur(client: Client, basvuru: Basvuru) -> None:
    _ek1_kaydet(client, basvuru, _KATKI)
    assert client.post(reverse("ek2_formu", args=[basvuru.pk]), _EK2).status_code == 302
    call_command("denetim_iscisi", "--bir-kez")
    assert _yukle(client, basvuru, Belge.Tur.EK2_PDF, "ek2.pdf", PDF).status_code == 302
    eski = set(basvuru.belgeler.filter(tur__startswith="EK2", etkin=True))
    assert len(eski) == 2
    _ek1_kaydet(client, basvuru, _KATKI | {"firma_adi": "Yeni Örnek"})
    call_command("denetim_iscisi", "--bir-kez")
    yeni = set(basvuru.belgeler.filter(tur__startswith="EK2", etkin=True))
    assert len(yeni) == 1 and not yeni & eski
    assert yeni.pop().tur == Belge.Tur.EK2_URETILEN


def _ek2_hazir(client: Client, basvuru: Basvuru) -> None:
    """EK-1 (ücretli) oluşturulur ve imzalanır; EK-2 formu kaydedilip EK-2 oluşturulur."""
    _ek1_kaydet(client, basvuru, _KATKI)
    _imzali_yukle(client, basvuru)
    assert client.post(reverse("ek2_formu", args=[basvuru.pk]), _EK2).status_code == 302
    call_command("denetim_iscisi", "--bir-kez")


@pytest.mark.usefixtures("engelli")
def test_imzali_ek2_yalniz_olusturulmus_ek2_varken_yuklenir(
    client: Client, basvuru: Basvuru
) -> None:
    _ek1_kaydet(client, basvuru, _KATKI)
    _imzali_yukle(client, basvuru)
    yanit = _yukle(client, basvuru, Belge.Tur.EK2_PDF, "ek2.pdf", PDF)
    assert yanit.status_code == 400 and "Önce EK-2 formunu" in yanit.content.decode()
    gonder = client.post(reverse("basvuru_gonder", args=[basvuru.pk]), _ONAY)
    assert gonder.status_code == 400 and "EK-2 formunu doldurup" in gonder.content.decode()
    assert not basvuru.belgeler.filter(tur=Belge.Tur.EK2_PDF).exists()
    # Form kaydedildi ama EK-2 henüz oluşturulmadı (iş kuyrukta): yine reddedilir.
    assert client.post(reverse("ek2_formu", args=[basvuru.pk]), _EK2).status_code == 302
    assert _yukle(client, basvuru, Belge.Tur.EK2_PDF, "ek2.pdf", PDF).status_code == 400
    call_command("denetim_iscisi", "--bir-kez")
    assert _yukle(client, basvuru, Belge.Tur.EK2_PDF, "ek2.pdf", PDF).status_code == 302


def test_dusurulen_ek2_nushasi_yeniden_yuklenemez(client: Client, basvuru: Basvuru) -> None:
    _ek2_hazir(client, basvuru)
    assert _yukle(client, basvuru, Belge.Tur.EK2_PDF, "ek2.pdf", PDF).status_code == 302
    # Firma bilgisi değişince oluşturulan ve imzalı EK-2 düşer.
    yeni = _EK2 | {"banka": "Başka Banka"}
    assert client.post(reverse("ek2_formu", args=[basvuru.pk]), yeni).status_code == 302
    call_command("denetim_iscisi", "--bir-kez")
    yanit = _yukle(client, basvuru, Belge.Tur.EK2_PDF, "ek2.pdf", PDF)
    assert yanit.status_code == 400 and "geçersiz sayıldı" in yanit.content.decode()
    yeni_nusha = PDF + b"\n%yeni"
    assert _yukle(client, basvuru, Belge.Tur.EK2_PDF, "ek2.pdf", yeni_nusha).status_code == 302


@pytest.mark.usefixtures("engelli")
def test_gonderimde_ek2_formu_gecerli_olmali(client: Client, basvuru: Basvuru) -> None:
    _ek2_hazir(client, basvuru)
    assert _yukle(client, basvuru, Belge.Tur.EK2_PDF, "ek2.pdf", PDF).status_code == 302
    # Veritabanında bozulmuş (ör. eski sürümden kalan) IBAN: gönderim durur.
    Ek2Formu.objects.update(iban="TR250012300000000000004567")
    yanit = client.post(reverse("basvuru_gonder", args=[basvuru.pk]), _ONAY)
    assert yanit.status_code == 400 and "EK-2 formunu doldurup" in yanit.content.decode()


@pytest.mark.usefixtures("engelli")
def test_masa_ek2_uretimini_izler(client: Client, basvuru: Basvuru) -> None:
    _ek1_kaydet(client, basvuru, _KATKI)
    _imzali_yukle(client, basvuru)
    assert client.post(reverse("ek2_formu", args=[basvuru.pk]), _EK2).status_code == 302
    ayrinti = reverse("basvuru_ayrinti", args=[basvuru.pk])
    masa = client.get(ayrinti).content.decode()
    assert "EK-2 <em>hazırlanıyor</em>" in masa
    DenetimIsi.objects.filter(tur=DenetimIsi.Tur.EK2_URETIM).update(
        durum=DenetimIsi.Durum.HATA
    )
    masa = client.get(ayrinti).content.decode()
    assert "EK-2 <em>oluşturulamadı</em>" in masa and "EK-2 formunu aç" in masa
    # Yeniden dene: form yeniden gönderilince hatalı iş iptal olur, yenisi kurulur.
    assert client.post(reverse("ek2_formu", args=[basvuru.pk]), _EK2).status_code == 302
    assert DenetimIsi.objects.filter(
        tur=DenetimIsi.Tur.EK2_URETIM, durum=DenetimIsi.Durum.BEKLIYOR
    ).exists()


@pytest.mark.usefixtures("engelli")
def test_ek2_duzeltmesi_masada_ek2_ister(
    client: Client, basvuru: Basvuru, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    _ek2_hazir(client, basvuru)
    assert _yukle(client, basvuru, Belge.Tur.EK2_PDF, "ek2.pdf", PDF).status_code == 302
    assert client.post(reverse("basvuru_gonder", args=[basvuru.pk]), _ONAY).status_code == 302
    client.force_login(komisyon)
    adres = reverse("komisyon_basvuru_ayrinti", args=[basvuru.pk])
    surum = client.get(adres).context["form"]["surum"].value()
    veri = _UYGUN | {"ek2_kase": "UYGUN_DEGIL", "ek2_imza": "UYGUN", "surum": surum}
    veri |= {"islem": "duzeltme_iste", "duzeltme_notu": "EK-2 kaşesi eksik, yeniden yükleyin."}
    assert client.post(adres, veri).status_code == 302
    basvuru.refresh_from_db()
    assert basvuru.durum == Basvuru.Durum.DUZELTME_BEKLIYOR
    assert not basvuru.belgeler.filter(tur=Belge.Tur.EK2_PDF, etkin=True).exists()

    client.force_login(ogrenci)
    masa = client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).content.decode()
    # İmzalı EK-1 reddedilmedi: masa doğrudan imzalı EK-2'yi ister.
    assert 'value="EK2_PDF"' in masa and 'name="tur" value="EK1_IMZALI"' not in masa
    gonder = reverse("basvuru_gonder", args=[basvuru.pk])
    assert client.post(gonder, _ONAY).status_code == 400
    assert _yukle(client, basvuru, Belge.Tur.EK2_PDF, "ek2.pdf", PDF).status_code == 400
    assert _yukle(client, basvuru, Belge.Tur.EK2_PDF, "ek2.pdf", PDF + b"\n%2").status_code == 302
    assert client.post(gonder, _ONAY).status_code == 302


def test_ek2_formu_yetkileri(
    client: Client, basvuru: Basvuru, komisyon: Kullanici, django_user_model
) -> None:
    _ek1_kaydet(client, basvuru, _KATKI)
    adres = reverse("ek2_formu", args=[basvuru.pk])
    assert client.get(adres).status_code == 200
    baska = django_user_model.objects.create_user(
        "baska@ornek.test", ogrenci_no="202313709046", first_name="Başka", last_name="Öğrenci"
    )
    client.force_login(baska)
    assert client.get(adres).status_code == 404
    assert client.post(adres, _EK2).status_code == 404
    client.force_login(komisyon)
    assert client.get(adres).status_code == 403
    client.force_login(basvuru.ogrenci)
    _komisyona_gonder_ek2li(client, basvuru)
    # K-38: EK-2 staj bitince gider; gönderimden sonra da düzeltilebilir, tamamlanınca kapanır.
    assert client.post(adres, _EK2 | {"banka": "X"}).status_code == 302
    Basvuru.objects.update(durum=Basvuru.Durum.TAMAMLANDI)
    assert client.post(adres, _EK2 | {"banka": "Y"}).status_code == 403
    assert client.get(adres).status_code == 403
    assert Ek2Formu.objects.get().banka == "X"


@pytest.mark.usefixtures("engelli")
def test_engelli_kipte_ek2_gonderimden_sonra_kilitli(client: Client, basvuru: Basvuru) -> None:
    _ek1_kaydet(client, basvuru, _KATKI)
    _komisyona_gonder_ek2li(client, basvuru)
    adres = reverse("ek2_formu", args=[basvuru.pk])
    assert client.post(adres, _EK2 | {"banka": "X"}).status_code == 403
    assert Ek2Formu.objects.get().banka == "Örnek Bankası"


def _komisyona_gonder_ek2li(client: Client, basvuru: Basvuru) -> None:
    _imzali_yukle(client, basvuru)
    assert client.post(reverse("ek2_formu", args=[basvuru.pk]), _EK2).status_code == 302
    call_command("denetim_iscisi", "--bir-kez")
    assert _yukle(client, basvuru, Belge.Tur.EK2_PDF, "ek2.pdf", PDF).status_code == 302
    assert client.post(reverse("basvuru_gonder", args=[basvuru.pk]), _ONAY).status_code == 302


def test_tc_vergi_no_sifreli_ve_statikte_maskeli(client: Client, basvuru: Basvuru) -> None:
    _ek1_kaydet(client, basvuru, _KATKI)
    tc = "10000000146"
    assert client.post(reverse("ek2_formu", args=[basvuru.pk]), _EK2 | {"vergi_no": tc}).url
    assert Ek2Formu.objects.get().vergi_no == tc
    with connection.cursor() as imlec:
        imlec.execute("SELECT vergi_no FROM basvurular_ek2formu")
        assert imlec.fetchone()[0] != tc
    sayfa = client.get(reverse("ek2_formu", args=[basvuru.pk])).content.decode()
    assert tc in sayfa and tc not in gizle(sayfa)
    assert "IBAN" in client.get(reverse("aydinlatma_metni")).content.decode()


@pytest.mark.usefixtures("engelli")
def test_eski_pdf_akisinda_ek2_gerekliligi(
    client: Client, ogrenci: Kullanici, settings, tmp_path
) -> None:
    settings.ON_KONTROL_MODEL, settings.MEDIA_ROOT = True, tmp_path
    client.force_login(ogrenci)
    assert client.post(reverse("basvuru_yeni"), BILGILER | {"ucret": "E"}).status_code == 200
    assert client.post(
        reverse("basvuru_yeni"), BILGILER | {"ucret": "E", "kamu_kurumu": "H"}
    ).status_code == 200
    assert client.post(reverse("basvuru_yeni"), BILGILER | _KATKI).status_code == 302
    basvuru = Basvuru.objects.get(ogrenci=ogrenci)
    assert basvuru.ek2_gerekli and basvuru.model_akisi
    assert client.get(reverse("ek2_formu", args=[basvuru.pk])).status_code == 404
    duzenle = client.get(reverse("basvuru_duzenle", args=[basvuru.pk]))
    assert duzenle.context["form"].initial["ucret"] == "E"
    assert _yukle(client, basvuru, Belge.Tur.EK1_PDF, "a.pdf", PDF).status_code == 302
    assert _yukle(client, basvuru, Belge.Tur.EK1_EXCEL, "a.xlsx", EXCEL).status_code == 302
    gonder = reverse("basvuru_gonder", args=[basvuru.pk])
    yanit = client.post(gonder, _ONAY)
    assert yanit.status_code == 400 and "İmzalı EK-2" in yanit.content.decode()
    assert _yukle(client, basvuru, Belge.Tur.EK2_PDF, "ek2.pdf", PDF).status_code == 302
    assert client.post(gonder, _ONAY).status_code == 302


def test_gocu_ucretli_eski_basvurulari_isaretler(client: Client, basvuru: Basvuru) -> None:
    _ek1_kaydet(client, basvuru, {"ucret": "E", "kamu_kurumu": "E"})
    basvuru.ek1_formu.__class__.objects.update(kamu_kurumu="")  # K-35 öncesi kayıt
    Basvuru.objects.update(ek2_gerekli=False)
    goc = import_module("basvurular.migrations.0015_ek2_formu")
    goc.ek2_geri_doldur(apps, None)
    basvuru.refresh_from_db()
    assert basvuru.ek2_gerekli and basvuru.ek1_formu.kamu_kurumu == "H"
    # Ücretsiz başvuruya dokunulmaz.
    basvuru.ek1_formu.__class__.objects.update(ucret="H", kamu_kurumu="")
    Basvuru.objects.update(ek2_gerekli=False)
    goc.ek2_geri_doldur(apps, None)
    basvuru.refresh_from_db()
    assert not basvuru.ek2_gerekli
