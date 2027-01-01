from collections import Counter
from io import StringIO
from pathlib import Path

import pytest
from basvurular.models import Basvuru, Bildirim, Kullanici
from django.core.management import CommandError, call_command
from django.test import Client
from django.urls import reverse
from django.utils import timezone

pytestmark = pytest.mark.django_db


def test_tanitim_verisi_dagilimi_tekrari_ve_ana_masa(
    client: Client, settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bugunu_sabitle
) -> None:
    bugunu_sabitle(2026, 12, 26)
    settings.MEDIA_ROOT = tmp_path
    settings.DEMO_GIRIS = True
    # Testte Word/LibreOffice açılmasın.
    for modul in ("denetim", "tanitim_verisi"):
        monkeypatch.setattr(f"basvurular.{modul}.pdf_donustur", lambda _: None)

    call_command("ornek_veri", tanitim=True, stdout=StringIO())
    kayitlar = list(Basvuru.objects.order_by("pk").values_list("pk", "durum"))
    call_command("ornek_veri", tanitim=True, stdout=StringIO())

    assert list(Basvuru.objects.order_by("pk").values_list("pk", "durum")) == kayitlar
    assert Counter(durum for _, durum in kayitlar) == {
        "TASLAK": 1,  # --tanitim'siz komutun başvurusu
        "INCELEMEDE": 6,
        "DUZELTME_BEKLIYOR": 2,
        "ONAYLANDI": 2,
        "BUROYA_GONDERILDI": 1,
        "STAJDA": 5,
        "DEFTER_YUKLENDI": 2,
        "TAMAMLANDI": 3,
        "REDDEDILDI": 1,
    }
    bugun = timezone.localdate()
    assert (
        Basvuru.objects.filter(
            durum="STAJDA",
            ek1_formu__baslangic__lte=bugun,
            ek1_formu__bitis__gte=bugun,
        ).count()
        == 5
    )
    assert not Bildirim.objects.exclude(durum=Bildirim.Durum.IPTAL).exists()
    assert set(Basvuru.objects.values_list("staj_turu", flat=True)) == {
        "ZORUNLU_1", "ZORUNLU_2", "DONEM",
    }
    donemler = Basvuru.objects.filter(staj_turu="DONEM").select_related("ek1_formu")
    assert {b.durum for b in donemler} == {"INCELEMEDE", "DUZELTME_BEKLIYOR"}
    assert all(b.ek1_formu.staj_gunleri == [0, 2, 4] for b in donemler)
    assert all(b.ek1_formu.ders_yok_beyani for b in donemler)
    assert all(
        b.belgeler.get(tur="EK1_URETILEN", etkin=True).ozgun_ad == "EK-1A.docx" for b in donemler
    )

    # K-39 eki: kaşesi reddedilen tanıtım başvurusunda eski imzalı nüsha geçersiz.
    for duzeltme in Basvuru.objects.filter(durum="DUZELTME_BEKLIYOR"):
        assert not duzeltme.belgeler.filter(tur="EK1_IMZALI", etkin=True).exists()

    client.force_login(Kullanici.objects.get(rol=Kullanici.Rol.KOMISYON))
    masa = client.get(reverse("ana_masa"))
    assert masa.context["bekleyen_sayisi"] == 6
    ilk = masa.context["ilk"]
    assert ilk.guncel_inceleme_id()
    ayrinti = client.get(reverse("komisyon_basvuru_ayrinti", args=[ilk.pk]))
    assert 'id="hoca-kontrolu"' in ayrinti.content.decode()
    assert 'id="madde-ayni_nusha"' in ayrinti.content.decode()


def test_tanitim_verisi_canli_ortamda_reddedilir(settings) -> None:
    settings.DEBUG = settings.DEMO_GIRIS = False
    with pytest.raises(CommandError, match="yalnız geliştirme/tanıtım ortamında"):
        call_command("ornek_veri", tanitim=True, stdout=StringIO())
    assert not Kullanici.objects.exists()


@pytest.mark.parametrize("gun", [(2027, 3, 1), (2027, 6, 15), (2027, 8, 20)])
def test_tanitim_verisi_donem_penceresi_disinda_yaz_olusturur(
    settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bugunu_sabitle, gun
) -> None:
    bugunu_sabitle(*gun)
    settings.MEDIA_ROOT = tmp_path
    settings.DEMO_GIRIS = True
    for modul in ("denetim", "tanitim_verisi"):
        monkeypatch.setattr(f"basvurular.{modul}.pdf_donustur", lambda _: None)

    call_command("ornek_veri", tanitim=True, stdout=StringIO())

    assert Basvuru.objects.exclude(durum="TASLAK").count() == 22
    assert not Basvuru.objects.filter(staj_turu="DONEM").exists()


def test_tanitim_bot_yanitlari_yalniz_ogrenci_bilgi_dosyalarini_kaynak_gosterir() -> None:
    from basvurular.tanitim_verisi import _BOT_SORULARI
    from django.conf import settings

    bilgi = {yol.name for yol in (Path(settings.BASE_DIR) / "bilgi").glob("*.md")}
    kaynaklar = {satir[3].split(" · ")[0] for satir in _BOT_SORULARI}
    assert kaynaklar <= bilgi, kaynaklar - bilgi
