import sqlite3
from contextlib import closing
from io import StringIO
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest
from basvurular import bot
from basvurular.bildirimler import bot_numaralarini_maskele, numaralari_maskele
from basvurular.bot_dizini import parcalari_bul, sss_bul
from basvurular.models import Basvuru, Bildirim, BotSorusu, Kullanici
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client

from staj_denetim.model_istemcisi import ModelIstemcisi

_URL = "/soru/"
_CUMARTESI = "Cumartesi çalışması için komisyon onayı gerekir."


@pytest.fixture
def dizin_yolu(tmp_path: Path, settings, db) -> Path:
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
    # W-41: varsayılan kaynak yalnız web/bilgi/ (iç analiz belgeleri çıkarıldı).
    assert parcalar[0].dosya == "staj_kurallari.md"
    assert "kaşe" in parcalar[0].metin
    assert "cumartesi" in parcalari_bul("Cumartesi sayılır mı?")[0].metin.lower()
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


def test_soru_maskelenip_kaydedilir_ve_loglanmaz(
    client: Client,
    ogrenci: Kullanici,
    dizinli: None,
    sahte_istemci: Mock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # K-37: W-09'daki "saklanmaz" kuralı kalktı; soru maskelenip saklanır, loga yazılmaz.
    client.force_login(ogrenci)
    soru = f"Cumartesi? kaydadegerolmayan-deneme-sorusu {'1' * 11}"
    sahte_istemci.tamamla.side_effect = httpx.ConnectError(soru)
    yanit = client.post(_URL, {"soru": soru})
    assert yanit.status_code == 200
    kayit = BotSorusu.objects.get(soran__isnull=False)
    assert kayit.soran == ogrenci and kayit.durum == BotSorusu.Durum.BEKLIYOR
    assert kayit.soru == "Cumartesi? kaydadegerolmayan-deneme-sorusu [numara gizlendi]"
    assert kayit.kaynaklar and all(" · " in k for k in kayit.kaynaklar)
    assert "Yapay zekâ yanıtı · komisyon kontrol edecek" in yanit.content.decode()
    assert "kaydadeger" not in caplog.text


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
    assert "cumartesi" in parcalari_bul("Cumartesi sayılır mı?")[0].metin.lower()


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


def test_kokun_ustundeki_veritabani_klasoru_engel_degil(tmp_path: Path, settings, db) -> None:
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


# --- W-36 (K-37): komisyon denetimi, puan, sık sorulanlar ---

_SORULAR = "/komisyon/sorular/"
_SORU = "Cumartesi çalışması staja sayılır mı?"


def _kayit(soran: Kullanici, **alanlar: object) -> BotSorusu:
    alanlar = {
        "soru": _SORU,
        "yanit": "Komisyon onaylarsa sayılır. [1]",
        "kaynaklar": ["kurallar.md · Cumartesi"],
        **alanlar,
    }
    return BotSorusu.objects.create(soran=soran, **alanlar)


def _islem(client: Client, kayit: BotSorusu, islem: str = "", **alanlar: object):
    veri = {f"s{kayit.pk}-{k}": v for k, v in {"islem": islem, **alanlar}.items()}
    return client.post(f"{_SORULAR}{kayit.pk}/", veri)


def _tazele(kayit: BotSorusu) -> BotSorusu:
    kayit.refresh_from_db()
    return kayit


def test_sss_eslesmesinde_model_cagrilmaz(
    client: Client, ogrenci: Kullanici, dizinli: None, sahte_istemci: Mock
) -> None:
    kaynak = _kayit(ogrenci, durum=BotSorusu.Durum.ONAYLANDI, sss=True, sss_soru=_SORU)
    _kayit(ogrenci, soru="Cumartesi kaşe sayılır mı?")
    bot.sss_guncelle()
    client.force_login(ogrenci)

    sayfa = client.post(_URL, {"soru": "CUMARTESİ çalışmam staja sayılır mı acaba?"})
    # UX5: yayımlanan yanıtta kaynak listesi olmadığı için [1] işaretleri düşer.
    assert "Komisyon onaylarsa sayılır." in sayfa.content.decode()
    assert "[1]" not in sayfa.content.decode()
    assert "Komisyon yanıtı" in sayfa.content.decode()
    sahte_istemci.tamamla.assert_not_called()
    yeni = BotSorusu.objects.order_by("-pk").first()
    assert not yeni.yapay_zeka and yeni.kaynak_sss == kaynak

    # Tek ortak sözcük ya da uzun, koşullu soru güçlü eşleşme değildir: model çağrılır.
    client.post(_URL, {"soru": "Cumartesi?"})
    client.post(_URL, {"soru": "Dönem stajında cumartesi çalışması staja kaç gün sayılır?"})
    assert sahte_istemci.tamamla.call_count == 2


@pytest.mark.parametrize(
    ("soru", "eslesir"),
    [
        ("cumartesi çalışmam staja sayılır mı", True),
        ("Staja cumartesi çalışması sayılır?", True),
        ("cumartesi çalışması sayılır", False),  # kayıtlı terimlerin %75'i
        ("Ek-1 dönem stajında cumartesi çalışması staja sayılır mı", False),
    ],
)
def test_sss_iki_yonlu_kapsama(dizin_yolu: Path, soru: str, eslesir: bool) -> None:
    from basvurular.bot_dizini import sss_dizinle

    sss_dizinle([(7, _SORU)])
    assert (sss_bul(soru) == 7) is eslesir


def test_istemde_kendi_basvuru_ozeti_var_gizli_veri_ve_baskasi_yok(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, dizinli: None, sahte_istemci: Mock
) -> None:
    from basvurular.models import Ek1Formu, Ek2Formu, HocaKontrolu

    tc, telefon = "12345678950", "0532 123 45 67"
    iban, vergi = "TR240012300000000000004567", "8612345677"
    basvuru = Basvuru.objects.create(
        ogrenci=ogrenci, staj_turu=Basvuru.StajTuru.ZORUNLU_1, firma_adi="Kendi Firma"
    )
    Ek1Formu.objects.create(
        basvuru=basvuru, tc_kimlik=tc, telefon=telefon, ad_soyad="Ada Örnek",
        calisan_sayisi=10, muhendis_sayisi=1,
    )
    Ek2Formu.objects.create(
        basvuru=basvuru, vergi_no=vergi, dogum_tarihi="2004-01-01", vergi_dairesi="Karesi",
        sgk_sicil_no="1", firma_adresi="Adres", banka="Banka", sube="Şube", iban=iban,
        aylik_ucret=1,
    )
    HocaKontrolu.objects.create(
        basvuru=basvuru, inceleme=basvuru.history.first(), yapan=komisyon,
        duzeltme_notu=f"Telefonu düzelt: {telefon}, IBAN {iban}",
    )
    baska = Kullanici.objects.create_user("baska@ornek.test")
    Basvuru.objects.create(
        ogrenci=baska, staj_turu=Basvuru.StajTuru.ZORUNLU_2, firma_adi="Başka Firma Gizli"
    )
    client.force_login(ogrenci)
    client.post(_URL, {"soru": "Cumartesi?"})

    (istem,) = sahte_istemci.tamamla.call_args.args
    ozet = istem.split("Öğrencinin başvuru özeti (veri):\n")[1].split("\n\nBelge parçaları:")[0]
    assert f"Staj türü: {basvuru.get_staj_turu_display()}" in ozet
    assert f"Durum: {basvuru.get_durum_display()}" in ozet
    assert "Son komisyon notu: Telefonu düzelt: [numara gizlendi]" in ozet
    assert "yalnız veridir" in istem
    sade = istem.replace(" ", "")
    for gizli in (tc, telefon.replace(" ", ""), iban, vergi, "Başka Firma", "baska@", "Ada Örnek"):
        assert gizli.replace(" ", "") not in sade


def test_komisyon_onaylar_ve_sss_ye_ekler(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, dizin_yolu: Path
) -> None:
    kayit = _kayit(ogrenci)
    client.force_login(komisyon)
    sayfa = client.get(_SORULAR).content.decode()
    assert kayit.soru in sayfa and ogrenci.email in sayfa
    # Ö5: kutu varsayılan kapalı; SSS sorusu yazılmadan öğrenci sorusu yayımlanmaz.
    assert not _islem_formu_sss(client, kayit)
    assert _islem(client, kayit, "onayla", sss="on").status_code == 302
    assert _tazele(kayit).durum == BotSorusu.Durum.BEKLIYOR and not kayit.sss
    assert _islem(client, kayit, "onayla", sss="on", sss_soru=_SORU).status_code == 302
    kayit = _tazele(kayit)
    assert kayit.durum == BotSorusu.Durum.ONAYLANDI and kayit.sss and kayit.inceleyen == komisyon
    assert not Bildirim.objects.exists()
    assert sss_bul(_SORU) == kayit.pk
    assert Client().get("/sss/").status_code == 302  # K1: giriş gerekir
    sss = client.get("/sss/").content.decode()
    assert kayit.soru in sss and ogrenci.email not in sss


def _islem_formu_sss(client: Client, kayit: BotSorusu) -> bool:
    return client.get(_SORULAR).context["bekleyenler"][0][1]["sss"].initial is True


def test_ozetli_yanit_sss_varsayilani_kapali(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, dizin_yolu: Path
) -> None:
    genel = _kayit(ogrenci)
    ozetli = _kayit(ogrenci, ozet_kullanildi=True)
    client.force_login(komisyon)
    formlar = {k.pk: f for k, f in client.get(_SORULAR).context["bekleyenler"]}
    assert formlar[genel.pk]["sss"].initial is False
    assert formlar[ozetli.pk]["sss"].initial is False
    _islem(client, ozetli, "onayla")  # kutu işaretsiz gönderilir
    assert not _tazele(ozetli).sss and sss_bul(_SORU) is None


def test_sss_soru_ve_yaniti_ayri_duzenlenir(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, dizin_yolu: Path
) -> None:
    kayit = _kayit(ogrenci, soru="Ben Ada, Örnek AŞ'de cumartesi çalıştım, sayılır mı?")
    client.force_login(komisyon)
    _islem(
        client, kayit, "duzenle", yanit=kayit.yanit, sss="on",
        sss_soru=_SORU, sss_yanit="Komisyon onayıyla sayılır.",
    )
    kayit = _tazele(kayit)
    assert kayit.durum == BotSorusu.Durum.ONAYLANDI and kayit.sss_soru == _SORU
    sss = client.get("/sss/").content.decode()
    assert _SORU in sss and "Komisyon onayıyla sayılır." in sss and "Ben Ada" not in sss
    assert sss_bul(_SORU) == kayit.pk


def test_komisyon_duzenler_bildirim_gider_ve_sss_de_cikar(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, dizinli: None, sahte_istemci: Mock
) -> None:
    kayit = _kayit(ogrenci)
    client.force_login(komisyon)
    _islem(
        client, kayit, "duzenle", yanit="Komisyon onayıyla sayılır, dilekçe verin.", sss="on",
        sss_soru=_SORU,
    )
    kayit = _tazele(kayit)
    assert kayit.durum == BotSorusu.Durum.DUZENLENDI
    assert kayit.komisyon_yaniti == "Komisyon onayıyla sayılır, dilekçe verin."
    assert kayit.yanit == "Komisyon onaylarsa sayılır. [1]"  # yapay zekâ yanıtı korunur
    bildirim = Bildirim.objects.get()
    assert bildirim.soru == kayit and bildirim.alici_eposta == ogrenci.email
    assert f"/soru/{kayit.pk}/" in bildirim.metin
    assert "dilekçe verin" in client.get("/sss/").content.decode()

    # K2: düzenlenmiş kaydı onaylamak (ör. puan için) düzeltmeyi silmez.
    _islem(client, kayit, "onayla", puan="4")
    kayit = _tazele(kayit)
    assert kayit.durum == BotSorusu.Durum.DUZENLENDI and "dilekçe" in kayit.komisyon_yaniti
    assert kayit.puan == 4 and Bildirim.objects.count() == 1

    client.force_login(ogrenci)
    sayfa = client.get("/soru/sorularim/").content.decode()
    assert "dilekçe verin" in sayfa and "Komisyon yanıtı" in sayfa
    sayfa = client.post(_URL, {"soru": _SORU}).content.decode()
    assert "dilekçe verin" in sayfa
    sahte_istemci.tamamla.assert_not_called()


def test_satir_sonu_farki_duzenleme_sayilmaz(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, dizin_yolu: Path
) -> None:
    kayit = _kayit(ogrenci, yanit="Birinci satır.\nİkinci satır. [1]")
    client.force_login(komisyon)
    _islem(client, kayit, "duzenle", yanit="  Birinci satır.  \r\nİkinci satır. [1]\r\n")
    kayit = _tazele(kayit)
    assert kayit.durum == BotSorusu.Durum.ONAYLANDI and kayit.komisyon_yaniti == ""
    assert not Bildirim.objects.exists()


def test_uzun_yanitta_islemler_calisir(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, dizin_yolu: Path
) -> None:
    uzun = "a" * 5000
    kayit = _kayit(ogrenci, yanit=uzun)
    client.force_login(komisyon)
    _islem(client, kayit, puan="3", yanit=uzun.replace("a", "a\r\n", 10))
    assert _tazele(kayit).puan == 3
    _islem(client, kayit, "onayla", yanit=uzun)
    assert _tazele(kayit).durum == BotSorusu.Durum.ONAYLANDI
    _islem(client, kayit, "duzenle", yanit=uzun + "b" * 10)
    assert _tazele(kayit).komisyon_yaniti == ""  # sınırı aşan düzenleme reddedilir
    _islem(client, kayit, "sil", yanit=uzun)
    assert _tazele(kayit).durum == BotSorusu.Durum.SILINDI


@pytest.mark.parametrize("yer_tutucu", BotSorusu.YER_TUTUCULAR)
def test_yer_tutucu_onaylanamaz_ve_sayilmaz(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, dizin_yolu: Path, yer_tutucu: str
) -> None:
    kayit = _kayit(ogrenci, yanit=yer_tutucu)
    client.force_login(komisyon)
    yanit = client.get(_SORULAR)
    assert dict(yanit.context["ozet"])["Yapay zekâ yanıtı"] == 0
    assert 'value="onayla"' not in yanit.content.decode()
    assert yanit.context["bekleyenler"][0][1]["sss"].initial is False
    _islem(client, kayit, "onayla", sss="on")
    _islem(client, kayit, "duzenle", yanit=yer_tutucu, sss="on")
    kayit = _tazele(kayit)
    assert kayit.durum == BotSorusu.Durum.BEKLIYOR and not kayit.sss
    _islem(client, kayit, "duzenle", yanit="Komisyona dilekçe verin.", sss="on", sss_soru=_SORU)
    kayit = _tazele(kayit)
    assert kayit.durum == BotSorusu.Durum.DUZENLENDI and kayit.sss


def test_sss_den_alinan_yanit_kaynaga_bagli(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, dizinli: None, sahte_istemci: Mock
) -> None:
    kaynak = _kayit(komisyon, durum=BotSorusu.Durum.ONAYLANDI, sss=True, sss_soru=_SORU)
    bot.sss_guncelle()
    client.force_login(ogrenci)
    client.post(_URL, {"soru": _SORU})
    alinan = BotSorusu.objects.get(soran=ogrenci)
    assert "onaylarsa" in client.get(f"/soru/{alinan.pk}/").content.decode()

    client.force_login(komisyon)
    _islem(client, kaynak, "duzenle", yanit="Yeni komisyon yanıtı.", sss_soru=_SORU)
    assert Bildirim.objects.filter(soru=alinan).exists()
    client.force_login(ogrenci)
    assert "Yeni komisyon yanıtı." in client.get(f"/soru/{alinan.pk}/").content.decode()

    client.force_login(komisyon)
    _islem(client, kaynak, "sil")
    client.force_login(ogrenci)
    sayfa = client.get(f"/soru/{alinan.pk}/").content.decode()
    assert "Komisyon bu yanıtı kaldırdı, komisyona sorun." in sayfa
    assert "Yeni komisyon yanıtı." not in sayfa
    assert Bildirim.objects.filter(soru=alinan).count() == 2


def test_komisyon_siler_ogrenci_yaniti_gormez(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, dizin_yolu: Path
) -> None:
    kayit = _kayit(ogrenci, durum=BotSorusu.Durum.ONAYLANDI, sss=True)
    client.force_login(komisyon)
    _islem(client, kayit, "sil")
    kayit = _tazele(kayit)
    assert kayit.durum == BotSorusu.Durum.SILINDI and not kayit.sss
    assert Bildirim.objects.get().konu == "Sorunuzun yanıtı kaldırıldı"
    client.force_login(ogrenci)
    for adres in ("/soru/sorularim/", f"/soru/{kayit.pk}/"):
        sayfa = client.get(adres).content.decode()
        assert "Komisyon bu yanıtı kaldırdı, komisyona sorun." in sayfa
        assert "Komisyon onaylarsa sayılır" not in sayfa
    assert kayit.soru not in client.get("/sss/").content.decode()


def test_puan_islemden_bagimsiz(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici, dizin_yolu: Path
) -> None:
    kayit = _kayit(ogrenci)
    client.force_login(komisyon)
    _islem(client, kayit, puan="2")  # puan düğmesi: yalnız puan gönderir
    kayit = _tazele(kayit)
    assert kayit.puan == 2 and kayit.durum == BotSorusu.Durum.BEKLIYOR
    _islem(client, kayit, "onayla")
    kayit = _tazele(kayit)
    assert kayit.puan == 2 and kayit.durum == BotSorusu.Durum.ONAYLANDI
    _islem(client, kayit, puan="9")
    assert _tazele(kayit).puan == 2

    _kayit(ogrenci, puan=4, durum=BotSorusu.Durum.DUZENLENDI, komisyon_yaniti="x")
    _kayit(ogrenci)
    yanit = client.get(_SORULAR)
    assert dict(yanit.context["ozet"]) == {
        "Yapay zekâ yanıtı": 3, "Ortalama puan": "3.0", "Onaylanan": "%50", "Düzenlenen": "%50",
    }
    assert yanit.context["bekleyen_soru"] == 1
    # Komisyonun yayımladığı 8 SSS (göç 0019) da incelenmiş olarak listede, düzenlenebilir.
    incelenen = [k for k, _ in yanit.context["incelenenler"] if k.soran]
    assert len(yanit.context["bekleyenler"]) == 1 and len(incelenen) == 2
    assert 'aria-pressed="true" aria-label="Puan 2"' in yanit.content.decode()


def test_ogrenci_baskasinin_sorusunu_goremez(client: Client, ogrenci: Kullanici) -> None:
    baska = Kullanici.objects.create_user("baska@ornek.test")
    kayit = _kayit(baska)
    client.force_login(ogrenci)
    assert client.get(f"/soru/{kayit.pk}/").status_code == 404
    assert kayit.soru not in client.get("/soru/sorularim/").content.decode()


@pytest.mark.django_db
@pytest.mark.parametrize("rol", [Kullanici.Rol.OGRENCI, Kullanici.Rol.YONETICI])
def test_komisyon_disi_rol_403(client: Client, rol: str) -> None:
    kullanici = Kullanici.objects.create_user("rol@ornek.test", rol=rol)
    kayit = _kayit(kullanici)
    client.force_login(kullanici)
    assert client.get(_SORULAR).status_code == 403
    assert _islem(client, kayit, "sil").status_code == 403
    assert _tazele(kayit).durum == BotSorusu.Durum.BEKLIYOR


def test_islem_get_ve_csrfsiz_post_reddedilir(
    ogrenci: Kullanici, komisyon: Kullanici, client: Client
) -> None:
    kayit = _kayit(ogrenci)
    client.force_login(komisyon)
    assert client.get(f"{_SORULAR}{kayit.pk}/").status_code == 405
    csrf = Client(enforce_csrf_checks=True)
    csrf.force_login(komisyon)
    assert _islem(csrf, kayit, "sil").status_code == 403
    assert _tazele(kayit).durum == BotSorusu.Durum.BEKLIYOR
