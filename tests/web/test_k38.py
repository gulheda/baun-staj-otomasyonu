"""W-38 (K-38): komisyonun güncel kuralları, herkese açık bilgi sayfası ve 8 sık sorulan soru."""

from importlib import import_module
from io import StringIO
from pathlib import Path

import pytest
from basvurular import bilgi, bot
from basvurular.bot_dizini import parcalari_bul, sss_bul
from basvurular.models import Basvuru, BotSorusu, HocaKontrolu, Kullanici
from basvurular.templatetags.arayuz import is_gunu
from django.apps import apps
from django.conf import settings
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from test_ek1_formu import _GIRDI
from test_ek1_formu import basvuru as basvuru  # noqa: F401  (fikstür)
from test_ek2_formu import _ek1_kaydet, _komisyona_gonder

pytestmark = pytest.mark.django_db
_GOC = import_module("basvurular.migrations.0019_komisyon_sss")


def test_cumartesi_beyani_komisyon_onayi_olmadan_sayilir(
    client: Client, basvuru: Basvuru, komisyon: Kullanici
) -> None:
    # 03.08–25.08.2026 Pzt–Cmt: 20 iş günü yalnız cumartesiler sayılırsa tutar.
    _ek1_kaydet(client, basvuru, {"cumartesi": "E", "bitis": "2026-08-25"})
    assert basvuru.belgeler.filter(tur="EK1_URETILEN", etkin=True).exists()
    assert basvuru.cumartesi_sayilir and is_gunu(basvuru) == 20
    yanit = client.post(reverse("ek1_formu", args=[basvuru.pk]), _GIRDI | {"bitis": "2026-08-25"})
    assert "Madde 26" in str(yanit.context["form"].errors)  # beyan yoksa cumartesi sayılmaz
    _ek1_kaydet(client, basvuru, {"cumartesi": "E", "bitis": "2026-08-25"})
    _komisyona_gonder(client, basvuru)
    client.force_login(komisyon)
    sayfa = client.get(reverse("komisyon_basvuru_ayrinti", args=[basvuru.pk])).content.decode()
    # Komisyon ekranında ayrı bir cumartesi onayı yok.
    assert not [m for m in HocaKontrolu(basvuru=basvuru).maddeler if "cumartesi" in m]
    assert "cumartesi onay" not in sayfa.lower()


def test_bilgi_sayfasi_girissiz_acilir(client: Client) -> None:
    yanit = client.get(reverse("bilgi"))
    assert yanit.status_code == 200
    sayfa = yanit.content.decode()
    basliklar = [baslik for baslik, _ in bilgi.konular(bilgi.KURALLAR.read_text("utf-8"))]
    assert len(basliklar) >= 10 and all(b in sayfa for b in basliklar)
    assert sayfa.count("<details") == len(basliklar) + 8
    for soru, _ in _GOC.SORULAR:
        assert soru in sayfa
    assert "10 gün önce" in sayfa and "20 iş günü" in sayfa and "30 gün içinde" in sayfa
    assert reverse("giris") in sayfa  # girişsiz ana eylem: başvuru için giriş
    assert all(adres in sayfa for _, _, adres in bilgi.BELGELER)
    assert reverse("bilgi") in client.get(reverse("giris")).content.decode()


def test_bilgi_sayfasi_ogrenci_sorularini_gostermez(client: Client, ogrenci: Kullanici) -> None:
    BotSorusu.objects.create(
        soran=ogrenci, soru="Kişisel soru", yanit="y", durum=BotSorusu.Durum.ONAYLANDI, sss=True,
        sss_soru="Komisyonun yazdığı soru",
    )
    assert "Komisyonun yazdığı soru" not in client.get(reverse("bilgi")).content.decode()
    client.force_login(ogrenci)
    sayfa = client.get(reverse("sss")).content.decode()
    assert "Komisyonun yazdığı soru" in sayfa and "Kişisel soru" not in sayfa


def test_sss_sekiz_onayli_soru_ve_goc_tekrari(client: Client, ogrenci: Kullanici) -> None:
    komisyonun = BotSorusu.objects.filter(soran__isnull=True)
    assert komisyonun.count() == 8
    assert all(k.sss_te and not k.yapay_zeka for k in komisyonun)
    _GOC.sss_ekle(apps, None)
    _GOC.sss_ekle(apps, None)
    assert komisyonun.count() == 8
    client.force_login(ogrenci)
    sayfa = client.get(reverse("sss")).content.decode()
    assert all(soru in sayfa for soru, _ in _GOC.SORULAR)


def test_sss_gocu_geri_alininca_yalniz_eklenenler_silinir(ogrenci: Kullanici) -> None:
    kaynak = BotSorusu.objects.get(soran=None, soru=_GOC.SORULAR[0][0])
    ogrencinin = BotSorusu.objects.create(
        soran=ogrenci, soru="Defter?", yanit=kaynak.yanit, kaynak_sss=kaynak,
        durum=BotSorusu.Durum.ONAYLANDI,
    )
    _GOC.sss_kaldir(apps, None)
    assert not BotSorusu.objects.filter(soran__isnull=True).exists()
    ogrencinin.refresh_from_db()
    assert ogrencinin.kaynak_sss is None and ogrencinin.yanit == kaynak.yanit


def test_sss_ve_kurallar_bot_dizininde(settings) -> None:
    settings.BOT_BILGI_DOSYALARI = (settings.BASE_DIR / "bilgi",)
    call_command("bot_dizinle", stdout=StringIO())
    kayit = BotSorusu.objects.get(soran=None, soru__startswith="Sicil fişi zarfını")
    assert sss_bul("Sicil fişi zarfını öğrenci işleri mi mühürler?") == kayit.pk
    assert bot._sss_yaniti("Sicil fişi zarfını öğrenci işleri mi mühürler?") == kayit
    assert any(p.dosya == "staj_kurallari.md" for p in parcalari_bul("EK-2 devlet katkısı"))


def test_bilgi_dosyalarinda_eski_kural_yok() -> None:
    eski = ("20 gün önce", "yarım gün sayılmaz", "cumartesi komisyon onayı", "komisyon onaylıysa")
    for yol in Path(settings.BASE_DIR / "bilgi").rglob("*.md"):
        metin = yol.read_text(encoding="utf-8").lower()
        assert not [e for e in eski if e in metin], yol.name
