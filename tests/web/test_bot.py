import sqlite3
from contextlib import closing
from io import StringIO
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest
from basvurular import bot
from basvurular.bildirimler import bot_numaralarini_maskele, numaralari_maskele
from basvurular.bot_dizini import parcalari_bul
from basvurular.models import Basvuru, Kullanici
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext

from staj_denetim.model_istemcisi import ModelIstemcisi

_URL = "/soru/"
_CUMARTESI = "Cumartesi çalışması için komisyon onayı gerekir."


@pytest.fixture
def dizin_yolu(tmp_path: Path, settings) -> Path:
    settings.BOT_DIZIN_YOLU = tmp_path / "bot.sqlite3"
    return settings.BOT_DIZIN_YOLU


@pytest.fixture
def kaynak(dizin_yolu: Path, settings) -> Path:
    bilgi = dizin_yolu.parent / "bilgi"
    bilgi.mkdir()
    dosya = bilgi / "kurallar.md"
    dosya.write_text(
        "# Staj\n\n## Takvim\n\n### Cumartesi\n\n" + _CUMARTESI + "\n\n"
        "### IŞIK\n\nIşık ve İMZA kontrol edilir.\n\n"
        "### Destek\n\nÇağrı bilgileri burada.\n\n"
        "### İlgisiz bölüm\n\nPazartesi günü için örnek açıklama.\n",
        encoding="utf-8",
    )
    settings.BOT_BILGI_DOSYALARI = (bilgi,)
    return dosya


@pytest.fixture
def dizinli(kaynak: Path) -> None:
    call_command("bot_dizinle", stdout=StringIO())


@pytest.fixture
def sahte_istemci(monkeypatch: pytest.MonkeyPatch) -> Mock:
    istemci = Mock(spec=ModelIstemcisi)
    istemci.tamamla.return_value = "Komisyon onayı gerekir. [1]"
    monkeypatch.setattr(bot, "_model_istemcisi", Mock(return_value=istemci))
    return istemci


def test_dizinleme_ve_turkce_arama(kaynak: Path) -> None:
    alt_klasor = kaynak.parent / "ek"
    alt_klasor.mkdir()
    (alt_klasor / "bilgi.TXT").write_text("Uygulama masası kapalıdır.", encoding="utf-8")
    call_command("bot_dizinle", stdout=StringIO())

    cumartesi = parcalari_bul('"CUMARTESİ" * OR sayılır mı?')
    assert cumartesi[0].metin == _CUMARTESI
    assert cumartesi[0].baslik == "Staj › Takvim › Cumartesi"
    assert parcalari_bul('"* OR NOT ( )"') == []
    for soru in ("ışık", "IŞIK", "İMZA", "imza"):
        assert parcalari_bul(soru)[0].baslik.endswith("IŞIK")
    assert parcalari_bul("isik") == []
    assert parcalari_bul("ÇAĞRI")[0].baslik.endswith("Destek")
    assert parcalari_bul("cagri") == []
    assert parcalari_bul("uygulama")[0].dosya == "bilgi.TXT"


def test_varsayilan_dizinde_form_kodu_ve_soru_konusu_birlikte_aranir(dizin_yolu: Path) -> None:
    call_command("bot_dizinle", stdout=StringIO())
    parcalar = parcalari_bul("EK-1'de kaşe nereye basılır?")
    assert parcalar[0].dosya == "ek1_denetim_kurallari.md"
    assert "İmza/Kaşe kutusunda" in parcalar[0].metin
    assert "Cumartesi" in parcalari_bul("Cumartesi sayılır mı?")[0].baslik
    assert parcalari_bul("EK-1'de zürafa var mı?") == []


def test_dizin_basliklari_ve_ortusmeyi_korur(kaynak: Path, dizin_yolu: Path) -> None:
    metin = " ".join(f"örnek{i}" for i in range(200))
    kaynak.write_text(f"# Staj\n\n## Koşullar\n\n{metin}", encoding="utf-8")
    call_command("bot_dizinle", stdout=StringIO())
    with closing(sqlite3.connect(dizin_yolu)) as baglanti:
        satirlar = baglanti.execute("SELECT baslik, metin FROM parcalar ORDER BY rowid").fetchall()
    assert len(satirlar) >= 2
    assert all(baslik == "Staj › Koşullar" and len(parca) <= 800 for baslik, parca in satirlar)
    for (_, onceki), (_, sonraki) in zip(satirlar, satirlar[1:], strict=False):
        assert sonraki[:90] in onceki[-100:]
    assert satirlar[-1][1].endswith("örnek199")


@pytest.mark.parametrize("yasak", ["veri/ornek.md", "onceki-Gercek-notlari.md"])
def test_yasak_kaynak_yolu_reddedilir(dizin_yolu: Path, settings, yasak: str) -> None:
    settings.BOT_BILGI_DOSYALARI = (dizin_yolu.parent / yasak,)
    with pytest.raises(CommandError, match="içeremez"):
        call_command("bot_dizinle", stdout=StringIO())
    assert not dizin_yolu.exists()


def test_yasak_hedefe_giden_sembolik_bag_reddedilir(kaynak: Path, dizin_yolu: Path) -> None:
    (kaynak.parent / "bag.md").symlink_to(dizin_yolu.parent / "gercek" / "ornek.md")
    with pytest.raises(CommandError, match="içeremez"):
        call_command("bot_dizinle", stdout=StringIO())
    assert not dizin_yolu.exists()


def test_eslesme_yoksa_model_cagrilmaz(
    client: Client, ogrenci: Kullanici, dizinli: None, sahte_istemci: Mock
) -> None:
    client.force_login(ogrenci)
    yanit = client.post(_URL, {"soru": "Zürafalar nerede?"})
    assert yanit.status_code == 200
    assert "Bu konuda belgelerde bilgi bulamadım; staj komisyonuna sorun." in yanit.content.decode()
    sahte_istemci.tamamla.assert_not_called()


def test_istemde_yalniz_maskeli_soru_ve_secilen_dort_parca_var(
    client: Client, ogrenci: Kullanici, kaynak: Path, sahte_istemci: Mock
) -> None:
    with kaynak.open("a", encoding="utf-8") as dosya:
        for i in range(5):
            dosya.write(f"\n## Ek açıklama {i}\n\nCumartesi için deneme metni {i}.\n")
    call_command("bot_dizinle", stdout=StringIO())
    basvuru = Basvuru.objects.create(ogrenci=ogrenci, staj_turu=Basvuru.StajTuru.ZORUNLU_1)
    client.force_login(ogrenci)
    tc, telefon = "1" * 11, "+90 (532) 123-45-67"
    soru = f"Cumartesi? T.C. {tc}, telefon {telefon}."
    yanit = client.post(_URL, {"soru": soru, "basvuru": basvuru.pk, "ad_soyad": "Örnek Öğrenci"})

    assert yanit.status_code == 200
    assert "no-store" in yanit.headers["Cache-Control"]
    sayfa = yanit.content.decode()
    assert "Komisyon onayı gerekir. [1]" in sayfa
    assert "Kaynaklar" in sayfa and "kurallar.md" in sayfa
    sahte_istemci.tamamla.assert_called_once()
    (istem,) = sahte_istemci.tamamla.call_args.args
    assert not sahte_istemci.tamamla.call_args.kwargs
    assert "Soru: Cumartesi? T.C. [numara gizlendi], telefon [numara gizlendi]." in istem
    assert all(metin not in istem for metin in (tc, telefon, ogrenci.email, "Örnek Öğrenci"))
    parcalar = yanit.context["parcalar"]
    assert len(parcalar) == 4
    assert istem.split("Belge parçaları:\n")[1].split("\n\n") == [
        f"[{sira}] {parca.dosya} · {parca.baslik}\n{parca.metin}"
        for sira, parca in enumerate(parcalar, start=1)
    ]


@pytest.mark.parametrize("hata", [httpx.ConnectError, httpx.ReadTimeout])
def test_model_hatasinda_ilgili_parca_gosterilir(
    client: Client, ogrenci: Kullanici, dizinli: None, sahte_istemci: Mock, hata: type[Exception]
) -> None:
    sahte_istemci.tamamla.side_effect = hata("Hata ayrıntısı")
    client.force_login(ogrenci)
    yanit = client.post(_URL, {"soru": "Cumartesi?"})
    assert yanit.status_code == 200
    sayfa = yanit.content.decode()
    assert "Yapay zekâ şu an kullanılamıyor, ilgili bölümler:" in sayfa
    assert _CUMARTESI in sayfa
    assert "Hata ayrıntısı" not in sayfa


@pytest.mark.parametrize("adres", ["https://model.ornek.test", "https://8.8.8.8"])
def test_web_harici_modeli_reddeder(
    client: Client, ogrenci: Kullanici, dizinli: None, monkeypatch: pytest.MonkeyPatch, adres: str
) -> None:
    monkeypatch.setenv("STAJ_MODEL_URL", adres)
    monkeypatch.setenv("STAJ_IZINLI_HOSTLAR", "model.ornek.test")
    monkeypatch.setenv("STAJ_SENTETIK_MOD", "1")
    kurucu = Mock()
    monkeypatch.setattr(bot, "OpenAIUyumluIstemci", kurucu)
    client.force_login(ogrenci)
    yanit = client.post(_URL, {"soru": "Cumartesi?"})

    assert yanit.status_code == 200
    assert _CUMARTESI in yanit.content.decode()
    kurucu.assert_not_called()


def test_yerel_model_adresi_ve_zaman_asimi_yapilandirilir(
    client: Client,
    ogrenci: Kullanici,
    dizinli: None,
    model_ortami: None,
    monkeypatch: pytest.MonkeyPatch,
    settings,
) -> None:
    monkeypatch.setenv("STAJ_MODEL_URL", "http://127.0.0.1:1234")
    settings.BOT_ZAMAN_ASIMI = 2.5
    kurucu = Mock()
    kurucu.return_value.tamamla.return_value = "Komisyon onayı gerekir. [1]"
    monkeypatch.setattr(bot, "OpenAIUyumluIstemci", kurucu)
    client.force_login(ogrenci)

    assert client.post(_URL, {"soru": "Cumartesi?"}).status_code == 200
    (ayarlar,) = kurucu.call_args.args
    assert ayarlar.model_url == "http://127.0.0.1:1234"
    assert ayarlar.model_adi == "ornek-model"
    assert ayarlar.zaman_asimi == 2.5


def test_soru_metni_kaydedilmez_ve_loglanmaz(
    client: Client,
    ogrenci: Kullanici,
    dizinli: None,
    dizin_yolu: Path,
    sahte_istemci: Mock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    client.force_login(ogrenci)
    soru = "Cumartesi? kaydadegerolmayan-deneme-sorusu"
    sahte_istemci.tamamla.side_effect = httpx.ConnectError(soru)
    with CaptureQueriesContext(connection) as sorgular:
        yanit = client.post(_URL, {"soru": soru})
    assert yanit.status_code == 200
    assert all(sorgu["sql"].startswith("SELECT") for sorgu in sorgular)
    with closing(sqlite3.connect(dizin_yolu)) as baglanti:
        assert len(baglanti.execute("SELECT kullanici, zaman FROM soru_sayaci").fetchall()) == 1
        assert "kayda" not in "\n".join(baglanti.iterdump())
    assert soru not in caplog.text
    assert soru not in yanit.content.decode()


def test_kota_kullaniciya_aittir_ve_bir_saat_sonra_acilir(
    client: Client,
    ogrenci: Kullanici,
    komisyon: Kullanici,
    dizinli: None,
    sahte_istemci: Mock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    simdi = 10_000.0
    monkeypatch.setattr(bot, "time", lambda: simdi)
    client.force_login(ogrenci)
    diger_oturum = Client()
    diger_oturum.force_login(ogrenci)
    for sira in range(20):
        oturum = client if sira % 2 == 0 else diger_oturum
        assert oturum.post(_URL, {"soru": "Cumartesi?"}).status_code == 200

    simdi += 3599
    call_command("bot_dizinle", stdout=StringIO())
    yanit = diger_oturum.post(_URL, {"soru": "Cumartesi?"})
    assert yanit.status_code == 429
    assert "Saatte en fazla 20 soru" in yanit.content.decode()
    assert sahte_istemci.tamamla.call_count == 20

    client.force_login(komisyon)
    assert client.post(_URL, {"soru": "Cumartesi?"}).status_code == 200
    simdi += 1
    assert diger_oturum.post(_URL, {"soru": "Cumartesi?"}).status_code == 200


def test_soru_bes_yuz_karakteri_asamaz(
    client: Client, ogrenci: Kullanici, dizinli: None, sahte_istemci: Mock
) -> None:
    client.force_login(ogrenci)
    yanit = client.post(_URL, {"soru": "a" * 501})
    assert yanit.context["form"].has_error("soru", "max_length")
    sahte_istemci.tamamla.assert_not_called()


def test_girissiz_kullanici_yonlendirilir(client: Client) -> None:
    assert client.get(_URL).url == "/giris/?next=/soru/"
    assert client.post(_URL, {"soru": "Cumartesi?"}).url == "/giris/?next=/soru/"


@pytest.mark.django_db
@pytest.mark.parametrize("rol", Kullanici.Rol.values)
def test_her_rol_sayfaya_ve_gezinme_baglantisina_erisebilir(client: Client, rol: str) -> None:
    client.force_login(Kullanici.objects.create_user("ornek@ornek.test", rol=rol))
    yanit = client.get(_URL)
    assert yanit.status_code == 200
    assert "Bu yanıtlar bilgilendirme amaçlıdır; kesin karar staj komisyonunundur." in (
        yanit.content.decode()
    )
    assert '<a href="/soru/">Soru sor</a>' in client.get("/", follow=True).content.decode()


def test_ekli_sozcuk_kaseyi_bulur(dizin_yolu: Path) -> None:
    call_command("bot_dizinle", stdout=StringIO())
    parcalar = parcalari_bul("kaşeyi nereye basmalıyım")
    assert any("kaşe" in parca.metin.lower() for parca in parcalar)
    assert "Cumartesi" in parcalari_bul("Cumartesi sayılır mı?")[0].baslik


@pytest.mark.parametrize("soru", ['"', "*", "( OR )", 'NEAR("kaşe*", 2)', "ne için olur 1 ?"])
def test_fts_sozdizimi_cokertmez(dizinli: None, soru: str) -> None:
    assert isinstance(parcalari_bul(soru), list)


@pytest.mark.parametrize(
    "metin",
    [
        "Staj 01.07.2025 - 31.07.2025 arasında",
        "01/07/2025-31/07/2025",
        "1.7.2025 31.7.2025",
        "2024-2025 ve 2025-2026 yılı",
        "2025-07-01 - 2025-07-31",
    ],
)
def test_bot_tarihleri_korur(metin: str) -> None:
    assert bot_numaralarini_maskele(metin) == metin


@pytest.mark.parametrize(
    "numara",
    [
        "12345678901",
        "123 456 789 01",
        "123.456-789_01",
        "05321234567",
        "5321234567",
        "0 (212) 123 45 67",
        "+90 532 123 45 67",
        "0532/123/45/67",
        "0532_123_45_67",
    ],
)
def test_tc_ve_telefon_botta_ve_epostada_maskelenir(numara: str) -> None:
    for maskele in (bot_numaralarini_maskele, numaralari_maskele):
        assert maskele(f"No: {numara}.") == "No: [numara gizlendi]."
    assert numara not in bot_numaralarini_maskele(f"{numara} 01.07.2025")
    assert "01.07.2025" in bot_numaralarini_maskele(f"{numara} 01.07.2025")


@pytest.mark.parametrize("yazim", ["ek 1", "ek1", "EK-1", "ek - 1"])
def test_belge_kodu_yazimlari_ayni_ve_tek_rakam_eslesmez(kaynak: Path, yazim: str) -> None:
    kaynak.write_text(
        "# Bir\n\nMadde 1 geçerlidir.\n\n# İki\n\nEK-1 formu.\n\n# Üç\n\nek1 eki.\n",
        encoding="utf-8",
    )
    call_command("bot_dizinle", stdout=StringIO())
    assert {parca.baslik for parca in parcalari_bul(yazim)} == {"İki", "Üç"}
    assert parcalari_bul(f"{yazim} kaşe") == []


def test_kokun_ustundeki_veritabani_klasoru_engel_degil(tmp_path: Path, settings) -> None:
    kok = tmp_path / "veritabani" / "staj"
    (kok / "bilgi").mkdir(parents=True)
    (kok / "bilgi" / "kural.md").write_text("Örnek kural.", encoding="utf-8")
    settings.BASE_DIR = kok / "web"
    settings.BOT_DIZIN_YOLU = kok / "bot.sqlite3"
    settings.BOT_BILGI_DOSYALARI = (Path("bilgi"),)
    call_command("bot_dizinle", stdout=StringIO())
    assert parcalari_bul("örnek")[0].dosya == "kural.md"

    (kok / "veri").mkdir()
    (kok / "bilgi" / "bag.md").symlink_to(kok / "veri" / "ornek.md")
    with pytest.raises(CommandError, match="içeremez"):
        call_command("bot_dizinle", stdout=StringIO())
