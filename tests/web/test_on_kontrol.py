from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from io import BytesIO
from pathlib import Path
from random import Random
from threading import Event
from typing import Any
from unittest.mock import Mock

import httpx
import pytest
from basvurular import denetim
from basvurular.models import (
    Basvuru,
    Belge,
    DenetimIsi,
    DenetimSonucu,
    Itiraz,
    Kullanici,
    MaddeSonucu,
)
from django.core.management import call_command
from django.db import connections, transaction
from django.test import Client
from django.urls import reverse
from reportlab.pdfbase.pdfmetrics import registerFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from test_basvuru_belgeleri import EXCEL, _yukle

from staj_denetim.alanlar import Ek1Alanlari
from staj_denetim.imza_kase import ImzaKaseOkumasi, KutuOkumasi
from staj_denetim.model_istemcisi import SahteIstemci
from staj_denetim.sentetik.uretici import _alanlari_uret
from staj_denetim.sentetik.varyantlar import Varyant
from staj_denetim.sonuc import Karar, KararTuru, KuralSonucu

pytestmark = pytest.mark.django_db
_ONAY = {"aydinlatma_okundu": "on"}
_YUKLEME = datetime(2026, 7, 10, 12, tzinfo=UTC)


def _alanlar() -> Ek1Alanlari:
    alanlar, _ = _alanlari_uret(Varyant("dogru", "Geçerli örnek başvuru."), Random(42))
    return alanlar.model_copy(update={"onay_tarihi": "09.07.2026"})


def _pdf() -> bytes:
    cikti = BytesIO()
    sayfa = Canvas(cikti, pagesize=(600, 800))
    registerFont(TTFont("Vera", "Vera.ttf"))
    sayfa.setFont("Vera", 12)
    sayfa.drawString(120, 400, "İmza/Kaşe")
    sayfa.drawString(120, 320, "Öğrencinin Onayı")
    sayfa.save()
    return cikti.getvalue()


def _yanitlar(
    alanlar: Ek1Alanlari | None = None,
    *,
    itiraz: bool = False,
    gerekce: str = "Örnek model gerekçesi.",
) -> list[str]:
    okuma = KutuOkumasi(var=True, islak=True, yapistirilmis_gorunum=False, gerekce=gerekce)
    sonuc = ImzaKaseOkumasi(
        yetkili_kase=okuma.model_copy(update={"var": False}),
        yetkili_imza=okuma.model_copy(update={"var": False if itiraz else None}),
        ogrenci_imza=okuma.model_copy(update={"var": not itiraz}),
    )
    return [(alanlar or _alanlar()).model_dump_json(), sonuc.model_dump_json()]


@pytest.fixture
def istemci_fabrikasi(settings, monkeypatch: pytest.MonkeyPatch, model_ortami: None) -> Mock:
    fabrika = Mock(side_effect=lambda _ayarlar: SahteIstemci(_yanitlar()))
    monkeypatch.setattr(denetim, "test_fabrikasi", fabrika, raising=False)
    monkeypatch.delenv("STAJ_SENTETIK_MOD", raising=False)
    monkeypatch.delenv("STAJ_IZINLI_HOSTLAR", raising=False)
    settings.DENETIM_ISTEMCI_FABRIKASI = "basvurular.denetim.test_fabrikasi"
    return fabrika


@pytest.fixture
def basvuru(client: Client, ogrenci: Kullanici, settings, tmp_path: Path) -> Basvuru:
    settings.ON_KONTROL_MODEL = True
    settings.MEDIA_ROOT = tmp_path
    client.force_login(ogrenci)
    basvuru = Basvuru.objects.create(
        ogrenci=ogrenci,
        staj_turu=Basvuru.StajTuru.ZORUNLU_1,
        firma_adi="Örnek Firma",
        baslangic_tarihi=date(2026, 8, 3),
        bitis_tarihi=date(2026, 8, 28),
    )
    assert _yukle(client, basvuru, Belge.Tur.EK1_PDF, "ornek.pdf", _pdf()).status_code == 302
    assert _yukle(client, basvuru, Belge.Tur.EK1_EXCEL, "ornek.xlsx", EXCEL).status_code == 302
    basvuru.belgeler.filter(tur=Belge.Tur.EK1_PDF).update(yukleme_zamani=_YUKLEME)
    return basvuru


def _gonder(client: Client, basvuru: Basvuru) -> None:
    assert client.post(reverse("basvuru_gonder", args=[basvuru.pk]), _ONAY).status_code == 302


def _kuyrugu_isle() -> None:
    call_command("denetim_iscisi", "--bir-kez")


@pytest.mark.parametrize(
    ("senaryo", "beklenen_durum"),
    [
        ("kural", Basvuru.Durum.DUZELTME_BEKLIYOR),
        ("model", Basvuru.Durum.INCELEMEDE),
        ("kapsam", Basvuru.Durum.DUZELTME_BEKLIYOR),
    ],
)
def test_gonderim_sonuc_etiketler_ve_sistem_gecmisi(
    client: Client,
    basvuru: Basvuru,
    istemci_fabrikasi: Mock,
    django_capture_on_commit_callbacks,
    senaryo: str,
    beklenen_durum: str,
) -> None:
    alanlar = _alanlar()
    if senaryo == "kural":
        alanlar = alanlar.model_copy(update={"telefon": ""})
    elif senaryo == "kapsam":
        alanlar = alanlar.model_copy(
            update={"sag_ust_ibare": "EK-1A", "baslik_metni": "Dönem İçi"}
        )
    elif senaryo == "model":
        alanlar = alanlar.model_copy(update={"calisan_sayisi": ""})
    istemci_fabrikasi.side_effect = lambda _: SahteIstemci(_yanitlar(alanlar))

    with django_capture_on_commit_callbacks(execute=True) as islemler:
        _gonder(client, basvuru)
        assert not DenetimIsi.objects.exists()
    assert len(islemler) == 1
    is_ = DenetimIsi.objects.get(basvuru=basvuru)
    assert is_.belge.tur == Belge.Tur.EK1_PDF
    assert is_.durum == DenetimIsi.Durum.BEKLIYOR
    ayrinti = reverse("basvuru_ayrinti", args=[basvuru.pk])
    once = client.get(ayrinti).content.decode()
    assert "ön kontrolde." in once
    assert 'http-equiv="refresh" content="5"' in once

    _kuyrugu_isle()
    is_.refresh_from_db()
    basvuru.refresh_from_db()
    assert is_.durum == DenetimIsi.Durum.BITTI and is_.deneme_sayisi == 1
    assert is_.sonuc.belge == is_.belge
    assert basvuru.durum == beklenen_durum
    gecmis = basvuru.history.first()
    assert gecmis.history_user is None
    assert "Ön kontrol sistemi" in gecmis.history_change_reason
    maddeler = {madde.madde: madde for madde in is_.sonuc.maddeler.all()}
    assert list(maddeler) == [*range(23), 25, 26]
    assert maddeler[0].kanit["sag_ust_ibare"] == alanlar.sag_ust_ibare
    assert all(madde.baslik and madde.gerekce for madde in maddeler.values())
    sayfa = client.get(ayrinti).content.decode()
    assert sayfa.count('<th scope="row">') == 25
    assert "Ön kontrol sürüyor" not in sayfa
    for madde, etiket in {
        "kural": {4: "Gönderimi durdur"},
        "model": {0: "Kuralı karşılıyor", 9: "Uyarı", 19: "Uyarı", 20: "Yeniden tara"},
        "kapsam": {0: "Kapsam dışı"},
    }[senaryo].items():
        assert maddeler[madde].etiket.value == etiket
        assert etiket in sayfa
    assert maddeler[0].gerekce in sayfa
    if senaryo == "model":
        assert {
            (madde.madde, madde.karar, madde.karar_turu)
            for madde in maddeler.values()
            if madde.karar != Karar.DOGRU
        } == {
            (9, Karar.YANLIS, KararTuru.MODEL),
            (19, Karar.YANLIS, KararTuru.MODEL_PDF),
            (20, Karar.BELIRSIZ, KararTuru.MODEL_PDF),
        }


def test_geri_alinan_gonderim_is_olusturmaz(
    client: Client, basvuru: Basvuru, django_capture_on_commit_callbacks,
) -> None:
    with django_capture_on_commit_callbacks(execute=True) as islemler:
        with pytest.raises(ValueError, match="geri al"), transaction.atomic():
            _gonder(client, basvuru)
            raise ValueError("geri al")
    assert not islemler
    assert not DenetimIsi.objects.exists()
    basvuru.refresh_from_db()
    assert basvuru.durum == Basvuru.Durum.TASLAK


def test_yeni_pdf_icin_yeni_is_olusturur_ve_eski_sonucu_saklar(
    client: Client, basvuru: Basvuru, istemci_fabrikasi: Mock, django_capture_on_commit_callbacks,
) -> None:
    alanlar = _alanlar().model_copy(update={"telefon": ""})
    istemci_fabrikasi.side_effect = lambda _: SahteIstemci(
        _yanitlar(alanlar, gerekce="Eski okuma.")
    )
    with django_capture_on_commit_callbacks(execute=True):
        _gonder(client, basvuru)
    _kuyrugu_isle()
    eski = DenetimSonucu.objects.get()
    ayrinti = reverse("basvuru_ayrinti", args=[basvuru.pk])
    assert "Eski okuma." in client.get(ayrinti).content.decode()

    assert _yukle(client, basvuru, Belge.Tur.EK1_PDF, "yeni.pdf", _pdf()).status_code == 302
    yeni_belge = basvuru.belgeler.get(etkin=True, tur=Belge.Tur.EK1_PDF)
    Belge.objects.filter(pk=yeni_belge.pk).update(yukleme_zamani=_YUKLEME)
    assert "Eski okuma." not in client.get(ayrinti).content.decode()

    with django_capture_on_commit_callbacks(execute=True):
        _gonder(client, basvuru)
    istemci_fabrikasi.side_effect = lambda _: SahteIstemci(_yanitlar(gerekce="Yeni okuma."))
    _kuyrugu_isle()
    assert DenetimIsi.objects.count() == DenetimSonucu.objects.count() == 2
    assert eski.maddeler.count() == 25
    assert DenetimSonucu.objects.get(belge=yeni_belge).maddeler.count() == 25
    sayfa = client.get(ayrinti).content.decode()
    assert "Yeni okuma." in sayfa and "Eski okuma." not in sayfa


def test_baglanti_hatasi_uc_deneme_ve_admin_yeniden_kuyruk(
    client: Client, basvuru: Basvuru, istemci_fabrikasi: Mock, django_capture_on_commit_callbacks,
    komisyon: Kullanici,
) -> None:
    denemeler = []

    def baglanti_hatasi(*args: Any, **kwargs: Any) -> str:
        denemeler.append(DenetimIsi.objects.get().deneme_sayisi)
        raise httpx.ConnectError("Model sunucusuna bağlanılamadı")

    sahte = SahteIstemci([])
    sahte.tamamla = Mock(side_effect=baglanti_hatasi)
    istemci_fabrikasi.side_effect = None
    istemci_fabrikasi.return_value = sahte
    with django_capture_on_commit_callbacks(execute=True):
        _gonder(client, basvuru)
    _kuyrugu_isle()
    is_ = DenetimIsi.objects.get()
    basvuru.refresh_from_db()
    assert denemeler == [1, 2, 3]
    assert is_.durum == DenetimIsi.Durum.HATA and is_.deneme_sayisi == 3
    assert "ConnectError" in is_.hata_metni
    assert basvuru.durum == Basvuru.Durum.ON_KONTROLDE
    assert not DenetimSonucu.objects.exists()
    assert "Ön kontrol tamamlanamadı" in client.get(
        reverse("basvuru_ayrinti", args=[basvuru.pk])
    ).content.decode()
    _kuyrugu_isle()
    assert denemeler == [1, 2, 3]

    client.force_login(komisyon)
    liste = reverse("admin:basvurular_denetimisi_changelist")
    ayrinti = reverse("admin:basvurular_denetimisi_change", args=[is_.pk])
    assert "ConnectError" in client.get(ayrinti).content.decode()
    assert client.post(ayrinti).status_code == 403
    islem = {"action": "yeniden_kuyruga_al", "_selected_action": is_.pk}
    assert client.post(liste, islem).status_code == 302
    is_.refresh_from_db()
    assert (is_.durum, is_.deneme_sayisi, is_.hata_metni) == (DenetimIsi.Durum.BEKLIYOR, 0, "")
    istemci_fabrikasi.side_effect = lambda _: SahteIstemci(_yanitlar())
    _kuyrugu_isle()
    is_.refresh_from_db()
    assert is_.durum == DenetimIsi.Durum.BITTI
    assert client.post(liste, islem).status_code == 302
    is_.refresh_from_db()
    assert (is_.durum, is_.deneme_sayisi) == (DenetimIsi.Durum.BITTI, 1)


def test_model_yeniden_erisilebilir_oldugunda_ayni_is_tamamlanir(
    client: Client, basvuru: Basvuru, istemci_fabrikasi: Mock, django_capture_on_commit_callbacks,
) -> None:
    erisilemeyen = SahteIstemci([])
    erisilemeyen.tamamla = Mock(side_effect=httpx.ConnectTimeout("Test zaman aşımı"))
    istemci_fabrikasi.side_effect = [erisilemeyen, SahteIstemci(_yanitlar())]
    with django_capture_on_commit_callbacks(execute=True):
        _gonder(client, basvuru)
    _kuyrugu_isle()
    is_ = DenetimIsi.objects.get()
    assert (is_.durum, is_.deneme_sayisi, is_.hata_metni) == (DenetimIsi.Durum.BITTI, 2, "")
    assert is_.sonuc.maddeler.count() == 25


# Temizlik sırasında veri migrasyonunun oluşturduğu auth kayıtlarını koru.
@pytest.mark.django_db(transaction=True, available_apps=["basvurular", "django.contrib.sessions"])
def test_iki_isci_ayni_isi_islemez(
    client: Client, basvuru: Basvuru, istemci_fabrikasi: Mock,
) -> None:
    basladi, devam = Event(), Event()

    def fabrika(_ayarlar: denetim.WebAyarlar) -> SahteIstemci:
        basladi.set()
        assert devam.wait(timeout=10)
        return SahteIstemci(_yanitlar())

    def arka_planda_isle() -> None:
        try:
            _kuyrugu_isle()
        finally:
            connections.close_all()

    istemci_fabrikasi.side_effect = fabrika
    _gonder(client, basvuru)
    with ThreadPoolExecutor(max_workers=1) as havuz:
        ilk_isci = havuz.submit(arka_planda_isle)
        try:
            assert basladi.wait(timeout=10)
            assert DenetimIsi.objects.get().durum == DenetimIsi.Durum.CALISIYOR
            _kuyrugu_isle()
            istemci_fabrikasi.assert_called_once()
        finally:
            devam.set()
        ilk_isci.result(timeout=10)
    is_ = DenetimIsi.objects.get()
    assert is_.durum == DenetimIsi.Durum.BITTI and is_.deneme_sayisi == 1
    assert DenetimSonucu.objects.count() == 1


@pytest.mark.parametrize("zaman_asimi", [None, 4])
def test_isci_suresi_dolan_isleri_deneme_sinirina_gore_kurtarir(
    client: Client, basvuru: Basvuru, istemci_fabrikasi: Mock, django_capture_on_commit_callbacks,
    monkeypatch: pytest.MonkeyPatch, settings, zaman_asimi: int | None,
) -> None:
    if zaman_asimi is not None:
        settings.DENETIM_IS_ZAMAN_ASIMI_DAKIKA = zaman_asimi
    with django_capture_on_commit_callbacks(execute=True):
        _gonder(client, basvuru)
    ilk = denetim.bekleyen_isi_al()
    assert ilk is not None and ilk.alinma_zamani is not None
    sinir = timedelta(minutes=zaman_asimi or 15)
    simdi = ilk.alinma_zamani + sinir + timedelta(seconds=1)
    monkeypatch.setattr(denetim.timezone, "now", lambda: simdi)
    taze = DenetimIsi.objects.create(
        basvuru=basvuru, belge=ilk.belge, durum=DenetimIsi.Durum.CALISIYOR,
        deneme_sayisi=1, alinma_zamani=simdi - sinir,
    )
    son_deneme = DenetimIsi.objects.create(
        basvuru=basvuru, belge=ilk.belge, durum=DenetimIsi.Durum.CALISIYOR,
        deneme_sayisi=3, alinma_zamani=ilk.alinma_zamani,
    )

    _kuyrugu_isle()

    ilk.refresh_from_db()
    taze.refresh_from_db()
    son_deneme.refresh_from_db()
    assert (ilk.durum, ilk.deneme_sayisi, ilk.alinma_zamani) == (DenetimIsi.Durum.BITTI, 2, None)
    assert ilk.sonuc.maddeler.count() == 25
    assert (taze.durum, taze.deneme_sayisi) == (DenetimIsi.Durum.CALISIYOR, 1)
    assert (son_deneme.durum, son_deneme.deneme_sayisi, son_deneme.alinma_zamani) == (
        DenetimIsi.Durum.HATA, 3, None,
    )
    assert "zaman aşımı" in son_deneme.hata_metni
    basvuru.refresh_from_db()
    assert basvuru.durum == Basvuru.Durum.ON_KONTROLDE
    istemci_fabrikasi.assert_called_once()


@pytest.mark.parametrize("hatali_yanit", [False, True])
def test_admin_calisan_isi_yeniden_kuyruga_alir_ve_eski_isci_kaydi_degistiremez(
    client: Client, basvuru: Basvuru, komisyon: Kullanici, istemci_fabrikasi: Mock,
    django_capture_on_commit_callbacks, monkeypatch: pytest.MonkeyPatch, hatali_yanit: bool,
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        _gonder(client, basvuru)
    ilk = denetim.bekleyen_isi_al()
    assert ilk is not None and ilk.alinma_zamani is not None
    simdi = ilk.alinma_zamani + timedelta(seconds=1)
    monkeypatch.setattr(denetim.timezone, "now", lambda: simdi)
    client.force_login(komisyon)
    liste = reverse("admin:basvurular_denetimisi_changelist")
    yeni = None

    def fabrika(_ayarlar: denetim.WebAyarlar) -> SahteIstemci:
        nonlocal yeni
        islem = {"action": "yeniden_kuyruga_al", "_selected_action": ilk.pk}
        assert client.post(liste, islem).status_code == 302
        is_ = DenetimIsi.objects.get(pk=ilk.pk)
        assert (is_.durum, is_.deneme_sayisi, is_.alinma_zamani) == (
            DenetimIsi.Durum.BEKLIYOR, 0, None,
        )
        yeni = denetim.bekleyen_isi_al()
        if hatali_yanit:
            raise RuntimeError("Örnek istemci hatası")
        return SahteIstemci(_yanitlar())

    istemci_fabrikasi.side_effect = fabrika
    denetim.isi_yurut(ilk)
    is_ = DenetimIsi.objects.get(pk=ilk.pk)
    assert yeni is not None and yeni.pk == ilk.pk
    assert (is_.durum, is_.deneme_sayisi, is_.alinma_zamani, is_.hata_metni) == (
        DenetimIsi.Durum.CALISIYOR, 1, simdi, "",
    )
    assert not DenetimSonucu.objects.exists()
    istemci_fabrikasi.side_effect = lambda _: SahteIstemci(_yanitlar())
    denetim.isi_yurut(yeni)
    is_.refresh_from_db()
    assert (is_.durum, is_.deneme_sayisi, is_.alinma_zamani) == (DenetimIsi.Durum.BITTI, 1, None)
    assert is_.sonuc.maddeler.count() == 25


@pytest.mark.parametrize("sentetik_mod", ["0", "1"])
def test_dis_model_adresi_pdf_acilmadan_reddedilir(
    client: Client, basvuru: Basvuru, istemci_fabrikasi: Mock, monkeypatch: pytest.MonkeyPatch,
    django_capture_on_commit_callbacks, sentetik_mod: str,
) -> None:
    monkeypatch.setenv("STAJ_MODEL_URL", "https://model.example.com")
    monkeypatch.setenv("STAJ_SENTETIK_MOD", sentetik_mod)
    monkeypatch.delenv("STAJ_MODEL_ADI")
    pdf_ac = Mock(side_effect=AssertionError("PDF açılmamalı."))
    monkeypatch.setattr(Belge._meta.get_field("dosya").storage, "open", pdf_ac)
    with django_capture_on_commit_callbacks(execute=True):
        _gonder(client, basvuru)
    _kuyrugu_isle()
    is_ = DenetimIsi.objects.get()
    basvuru.refresh_from_db()
    assert is_.durum == DenetimIsi.Durum.HATA and is_.deneme_sayisi == 1
    assert is_.hata_metni.startswith("GuvenlikHatasi")
    assert basvuru.durum == Basvuru.Durum.ON_KONTROLDE
    assert not DenetimSonucu.objects.exists()
    pdf_ac.assert_not_called()
    istemci_fabrikasi.assert_not_called()


def test_yalniz_sahibi_uyari_olan_imza_ve_kaseye_bir_kez_itiraz_eder(
    client: Client, basvuru: Basvuru, ogrenci: Kullanici, komisyon: Kullanici,
    istemci_fabrikasi: Mock, django_capture_on_commit_callbacks,
) -> None:
    istemci_fabrikasi.side_effect = lambda _: SahteIstemci(
        _yanitlar(_alanlar().model_copy(update={"calisan_sayisi": ""}), itiraz=True)
    )
    with django_capture_on_commit_callbacks(execute=True):
        _gonder(client, basvuru)
    _kuyrugu_isle()
    maddeler = {madde.madde: madde for madde in DenetimSonucu.objects.get().maddeler.all()}
    adresler = {
        no: reverse("itiraz_birak", args=[basvuru.pk, maddeler[no].pk])
        for no in (0, 9, 19, 20, 22)
    }
    girdi = {"metin": "Belgede imza veya kaşe mevcut."}
    client.force_login(Kullanici.objects.create_user("diger@ornek.test"))
    assert client.post(adresler[19], girdi).status_code == 404
    client.force_login(komisyon)
    assert client.post(adresler[19], girdi).status_code == 403
    client.force_login(ogrenci)
    for no in (0, 9):
        assert client.post(adresler[no], girdi).status_code == 403
    assert client.get(adresler[19]).status_code == 405
    for gecersiz in (" ", "x" * 501):
        assert client.post(adresler[19], {"metin": gecersiz}).status_code == 400
    assert not Itiraz.objects.exists()
    for no in (19, 20, 22):
        assert client.post(adresler[no], girdi).status_code == 302
    assert client.post(adresler[19], {"metin": "Yeni açıklama"}).status_code == 400
    assert Itiraz.objects.count() == 3
    assert Itiraz.objects.get(madde_sonucu=maddeler[19]).metin == girdi["metin"]
    assert "İtiraz kaydedildi" in client.get(
        reverse("basvuru_ayrinti", args=[basvuru.pk])
    ).content.decode()
    basvuru.refresh_from_db()
    assert basvuru.durum == Basvuru.Durum.INCELEMEDE
    assert basvuru.history.count() == 3


def test_komisyon_admin_listelerini_ve_salt_okunur_itirazlari_gorur(
    client: Client, basvuru: Basvuru, istemci_fabrikasi: Mock, django_capture_on_commit_callbacks,
    komisyon: Kullanici, ogrenci: Kullanici,
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        _gonder(client, basvuru)
    _kuyrugu_isle()
    sonuc = DenetimSonucu.objects.get()
    madde = sonuc.maddeler.get(madde=19)
    itiraz = Itiraz.objects.create(madde_sonucu=madde, metin="Kaşe belgenin üzerinde.")
    client.force_login(komisyon)
    for model in ("basvuru", "belge", "denetimisi", "denetimsonucu", "itiraz"):
        assert client.get(reverse(f"admin:basvurular_{model}_changelist")).status_code == 200
    liste = reverse("admin:basvurular_itiraz_changelist")
    assert list(client.get(liste).context["cl"].result_list) == [itiraz]
    for admin_ad, pk, gosterilen in (
        ("denetimsonucu", sonuc.pk, madde.gerekce),
        ("itiraz", itiraz.pk, itiraz.metin),
    ):
        admin_ad = f"admin:basvurular_{admin_ad}"
        ayrinti = reverse(f"{admin_ad}_change", args=[pk])
        assert gosterilen in client.get(ayrinti).content.decode()
        assert client.post(ayrinti).status_code == 403
        assert client.get(reverse(f"{admin_ad}_add")).status_code == 403
        assert client.post(reverse(f"{admin_ad}_delete", args=[pk])).status_code == 403

    client.force_login(ogrenci)
    assert client.get(liste).url == f"{reverse('admin:login')}?next={liste}"


def test_imza_maddesinde_dogru_veya_belirsiz_sonuca_itiraz_edilemez(
    client: Client, basvuru: Basvuru, istemci_fabrikasi: Mock, django_capture_on_commit_callbacks,
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        _gonder(client, basvuru)
    _kuyrugu_isle()
    maddeler = DenetimSonucu.objects.get().maddeler
    for no, karar in ((20, Karar.BELIRSIZ), (22, Karar.DOGRU)):
        madde = maddeler.get(madde=no)
        assert madde.karar == karar
        adres = reverse("itiraz_birak", args=[basvuru.pk, madde.pk])
        assert client.post(adres, {"metin": "İmza belgede mevcut."}).status_code == 403
    assert not Itiraz.objects.exists()


@pytest.mark.parametrize(
    ("tur", "donem"), [(Basvuru.StajTuru.ZORUNLU_1, False), (Basvuru.StajTuru.DONEM, True)]
)
def test_model_yolu_staj_turunu_kurala_iletir(
    client: Client,
    basvuru: Basvuru,
    istemci_fabrikasi: Mock,
    django_capture_on_commit_callbacks,
    monkeypatch: pytest.MonkeyPatch,
    tur: str,
    donem: bool,
) -> None:
    Basvuru.objects.filter(pk=basvuru.pk).update(staj_turu=tur)
    casus = Mock(wraps=denetim.belge_denetle)
    monkeypatch.setattr(denetim, "belge_denetle", casus)
    with django_capture_on_commit_callbacks(execute=True):
        _gonder(client, basvuru)
    _kuyrugu_isle()
    assert casus.call_args.kwargs["donem_staji"] is donem
    madde_26 = MaddeSonucu.objects.get(sonuc__belge__basvuru=basvuru, madde=26)
    assert madde_26.kanit["donem_staji"] is donem
    beklenen = Karar.YANLIS if donem else Karar.DOGRU  # Ağustos tarihleri dönem dışında
    assert madde_26.karar == beklenen


def test_model_ve_pdf_metnindeki_nul_veritabanina_yazilmaz(basvuru: Basvuru) -> None:
    belge = basvuru.belgeler.get(tur=Belge.Tur.EK1_PDF)
    sonuc = KuralSonucu(
        madde=3, baslik="Ba\x00şlık", karar=Karar.DOGRU, karar_turu=KararTuru.KURAL,
        gerekce="Ok\x00undu.", kanit={"me\x00tin": ["Fir\x00ma", 2]},
    )
    (madde,) = denetim.maddeleri_kaydet(belge, [sonuc])
    madde = MaddeSonucu.objects.get(pk=madde.pk)
    assert (madde.baslik, madde.gerekce, madde.kanit) == (
        "Başlık", "Okundu.", {"metin": ["Firma", 2]}
    )
