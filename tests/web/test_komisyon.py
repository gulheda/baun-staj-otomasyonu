from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path
from random import Random
from unittest.mock import Mock

import pytest
from basvurular import denetim
from basvurular.belgeler import belge_kaydet
from basvurular.models import (
    Basvuru,
    Belge,
    BelgeErisimKaydi,
    DenetimIsi,
    Ek1Formu,
    HocaKontrolu,
    Itiraz,
    Kullanici,
    MaddeSonucu,
)
from django.core.files.base import ContentFile
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from staj_denetim.sentetik.uretici import _kimlik_numarasi
from staj_denetim.sonuc import Karar, KararTuru

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.4\n% Sentetik EK-1\n"
UYGUN = dict.fromkeys(HocaKontrolu.MADDELER, HocaKontrolu.Secim.UYGUN)


@pytest.fixture(autouse=True)
def model_yasak(settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    fabrika = Mock(side_effect=AssertionError("Komisyon akışı modeli çağırdı"))
    monkeypatch.setattr(denetim, "komisyon_test_fabrikasi", fabrika, raising=False)
    monkeypatch.setattr(denetim, "_istemciyi_olustur", fabrika)
    settings.DENETIM_ISTEMCI_FABRIKASI = "basvurular.denetim.komisyon_test_fabrikasi"
    yield
    fabrika.assert_not_called()


@pytest.fixture
def basvuru(client: Client, ogrenci: Kullanici, settings, tmp_path: Path) -> Basvuru:
    settings.MEDIA_ROOT = tmp_path
    settings.ON_KONTROL_MODEL = True
    basvuru = Basvuru.objects.create(
        ogrenci=ogrenci,
        staj_turu=Basvuru.StajTuru.ZORUNLU_1,
        firma_adi="Örnek Firma",
        baslangic_tarihi=date(2026, 8, 3),
        bitis_tarihi=date(2026, 8, 28),
    )
    Ek1Formu.objects.create(
        basvuru=basvuru,
        ogrenci_no="202313709045",
        ad_soyad="Ayşe Yılmaz",
        tc_kimlik=_kimlik_numarasi(Random(42), yabanci=False, onuncu_hane_bozuk=False),
        eposta="ogrenci@ornek.test",
        telefon="0532 123 45 67",
        firma_adi=basvuru.firma_adi,
        faaliyet_alani="Yazılım",
        firma_telefonu="444 1 234",
        firma_epostasi="firma@ornek.test",
        calisan_sayisi=5,
        muhendis_sayisi=2,
        muhendis_alanlari=["Bilgisayar"],
        yurt_disi="H",
        baslangic=basvuru.baslangic_tarihi,
        bitis=basvuru.bitis_tarihi,
        cumartesi="H",
        ucret="H",
        yetkili_ad_soyad="Deniz Örnek",
        yetkili_unvan="Proje sorumlusu",
        yetkili_eposta="yetkili@ornek.test",
        yetkili_telefon="444 1 234",
    )
    for tur, ad in [(Belge.Tur.EK1_IMZALI, "imzali.pdf"), (Belge.Tur.EK1_URETILEN, "EK-1.pdf")]:
        belge_kaydet(Belge(basvuru=basvuru, tur=tur, yukleyen=ogrenci), ContentFile(PDF, name=ad))
    client.force_login(ogrenci)
    assert _yeniden_gonder(client, basvuru) == 302
    basvuru.refresh_from_db()
    assert basvuru.durum == Basvuru.Durum.INCELEMEDE
    return basvuru


def _yeniden_gonder(client: Client, basvuru: Basvuru) -> int:
    return client.post(
        reverse("basvuru_gonder", args=[basvuru.pk]), {"aydinlatma_okundu": "on"}
    ).status_code


def _ayrinti(basvuru: Basvuru) -> str:
    return reverse("komisyon_basvuru_ayrinti", args=[basvuru.pk])


def _surum(client: Client, basvuru: Basvuru) -> str:
    return client.get(_ayrinti(basvuru)).context["form"]["surum"].value()


def test_rol_yetkileri_ve_liste_filtreleri(
    client: Client, basvuru: Basvuru, komisyon: Kullanici
) -> None:
    diger = Kullanici.objects.create_user(
        "diger@ornek.test", first_name="Deniz", last_name="Örnek", ogrenci_no="202413709001"
    )
    onceki = Basvuru.objects.create(
        ogrenci=diger,
        staj_turu=Basvuru.StajTuru.ZORUNLU_2,
        durum=Basvuru.Durum.INCELEMEDE,
        aydinlatma_okuma_zamani=basvuru.aydinlatma_okuma_zamani - timedelta(days=1),
    )
    taslak = Basvuru.objects.create(ogrenci=diger, staj_turu=Basvuru.StajTuru.ZORUNLU_2)
    adres = reverse("komisyon")
    assert client.get(adres).status_code == 403
    assert client.get(_ayrinti(basvuru)).status_code == 403
    assert client.post(_ayrinti(basvuru), {"islem": "kaydet"}).status_code == 403

    client.force_login(komisyon)
    assert list(client.get(adres).context["basvurular"]) == [basvuru, onceki]
    assert list(client.get(adres, {"siralama": "eski"}).context["basvurular"]) == [onceki, basvuru]
    assert set(client.get(adres, {"durum": ""}).context["basvurular"]) == {basvuru, onceki, taslak}
    for filtre in [
        {"arama": "Ayşe   Yılmaz"},
        {"arama": "13709045"},
        {"gonderim_tarihi": timezone.localdate(basvuru.aydinlatma_okuma_zamani).isoformat()},
    ]:
        assert list(client.get(adres, filtre).context["basvurular"]) == [basvuru]
    for filtre in [
        {"arama": "Deniz Örnek"},
        {"arama": "13709001"},
        {"staj_turu": onceki.staj_turu},
    ]:
        assert list(client.get(adres, filtre).context["basvurular"]) == [onceki]
    taslaklar = client.get(adres, {"durum": Basvuru.Durum.TASLAK}).context["basvurular"]
    assert list(taslaklar) == [taslak]
    assert client.get(adres, {"gonderim_tarihi": "geçersiz"}).context["filtre"].errors
    assert client.get(_ayrinti(onceki)).status_code == 200

    yonetici = Kullanici.objects.create_user("yonetici@ornek.test", rol=Kullanici.Rol.YONETICI)
    client.force_login(yonetici)
    assert list(client.get(adres).context["basvurular"]) == [basvuru, onceki]
    assert client.get(_ayrinti(basvuru)).context["form"] is None
    assert client.post(_ayrinti(basvuru), {"islem": "onayla"}).status_code == 403


@pytest.mark.parametrize("alan", HocaKontrolu.MADDELER)
@pytest.mark.parametrize("secim", ["", HocaKontrolu.Secim.UYGUN_DEGIL])
def test_eksik_veya_uygunsuz_kontrol_onayi_engeller(
    client: Client, basvuru: Basvuru, komisyon: Kullanici, alan: str, secim: str
) -> None:
    client.force_login(komisyon)
    yanit = client.post(
        _ayrinti(basvuru),
        UYGUN | {alan: secim, "surum": _surum(client, basvuru), "islem": "onayla"},
    )
    assert yanit.status_code == 400
    assert "beş kontrolün de uygun olması" in yanit.content.decode()
    basvuru.refresh_from_db()
    assert basvuru.durum == Basvuru.Durum.INCELEMEDE
    assert not basvuru.hoca_kontrolleri.exists()


def test_onay_ve_durum_gecmisi(client: Client, basvuru: Basvuru, komisyon: Kullanici) -> None:
    client.force_login(komisyon)
    adres = _ayrinti(basvuru)
    assert 'id="onayla" disabled' in client.get(adres).content.decode()
    kayit = UYGUN | {"surum": _surum(client, basvuru), "islem": "kaydet"}
    assert client.post(adres, kayit).url == adres
    assert 'id="onayla" disabled' not in client.get(adres).content.decode()
    veri = UYGUN | {"surum": _surum(client, basvuru), "islem": "onayla"}
    assert client.post(adres, veri).url == adres
    basvuru.refresh_from_db()
    assert basvuru.durum == Basvuru.Durum.ONAYLANDI
    assert basvuru.history.first().history_user == komisyon
    assert basvuru.history.first().history_change_reason == "INCELEMEDE → ONAYLANDI"
    sayfa = client.get(adres).content.decode()
    assert "INCELEMEDE → ONAYLANDI" in sayfa and komisyon.email in sayfa
    assert "Önceki hoca kontrolleri" in sayfa
    assert client.post(adres, veri).status_code == 409
    assert basvuru.hoca_kontrolleri.count() == 2
    assert not DenetimIsi.objects.exists()


def test_hoca_karari_maddeleri_gunceller_ve_onceki_degerleri_saklar(
    client: Client, basvuru: Basvuru, komisyon: Kullanici, ogrenci: Kullanici
) -> None:
    komisyon.first_name, komisyon.last_name = "Deniz", "Örnek"
    komisyon.save(update_fields=["first_name", "last_name"])
    maddeler = MaddeSonucu.objects.filter(sonuc__belge__basvuru=basvuru)
    diger_maddeler = maddeler.exclude(madde__range=(19, 22)).values()
    diger_degerler = list(diger_maddeler)
    itirazli = maddeler.get(madde=20)
    madde_degerleri = {"karar": Karar.YANLIS, "karar_turu": KararTuru.MODEL_PDF, "kanit": {"a": 1}}
    maddeler.filter(pk=itirazli.pk).update(**madde_degerleri)
    Itiraz.objects.create(madde_sonucu=itirazli, metin="Taramada imzam görünüyor.")
    client.force_login(komisyon)
    adres = _ayrinti(basvuru)
    assert len(client.get(adres).context["maddeler"]) == 25
    veri = UYGUN | {
        "yetkili_imzasi": HocaKontrolu.Secim.UYGUN_DEGIL,
        "not_metni": "Elle görüldü.",
        "surum": _surum(client, basvuru),
        "islem": "kaydet",
    }
    assert client.post(adres, veri).url == adres
    kontrol = basvuru.hoca_kontrolleri.get()
    assert kontrol.yapan == komisyon and not kontrol.tumu_uygun
    assert "Taramada imzam görünüyor." in client.get(adres).content.decode()
    for madde in maddeler.filter(madde__range=(19, 22)):
        assert madde.karar_turu == MaddeSonucu.KararTuru.HOCA
        assert madde.karar == (Karar.YANLIS if madde.madde == 20 else Karar.DOGRU)
        assert madde.gerekce == "Komisyon üyesi kontrolü: Deniz Örnek\nElle görüldü."
        assert madde.kanit == {"hoca_kontrolu_id": kontrol.pk}
        yeni, eski = madde.history.all()
        assert yeni.history_user == komisyon
        assert eski.karar_turu != MaddeSonucu.KararTuru.HOCA
        assert eski.karar == (Karar.YANLIS if madde.madde == 20 else Karar.BELIRSIZ)
        assert eski.kanit == ({"a": 1} if madde.madde == 20 else {})
    assert list(diger_maddeler.all()) == diger_degerler
    client.force_login(ogrenci)
    itiraz = reverse("itiraz_birak", args=[basvuru.pk, itirazli.pk])
    assert client.post(itiraz, {"metin": "Hoca kararı"}).status_code == 403
    sayfa = client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).content.decode()
    assert "Elle görüldü." in sayfa


def test_hoca_secimini_temizleyebilir(
    client: Client, basvuru: Basvuru, komisyon: Kullanici
) -> None:
    client.force_login(komisyon)
    adres = _ayrinti(basvuru)
    kayit = UYGUN | {"surum": _surum(client, basvuru), "islem": "kaydet"}
    assert client.post(adres, kayit).url == adres
    kayit |= {"surum": _surum(client, basvuru), "yetkili_imzasi": ""}
    assert client.post(adres, kayit).url == adres
    madde = MaddeSonucu.objects.get(sonuc__belge__basvuru=basvuru, madde=20)
    assert madde.karar == Karar.BELIRSIZ and madde.karar_turu == MaddeSonucu.KararTuru.HOCA
    assert list(madde.history.values_list("karar", flat=True)) == [
        Karar.BELIRSIZ,
        Karar.DOGRU,
        Karar.BELIRSIZ,
    ]
    assert 'id="onayla" disabled' in client.get(adres).content.decode()


def test_duzeltme_notu_zorunlu_ve_ogrenciye_gorunur(
    client: Client, basvuru: Basvuru, komisyon: Kullanici, ogrenci: Kullanici
) -> None:
    client.force_login(komisyon)
    adres = _ayrinti(basvuru)
    veri = UYGUN | {
        "firma_kasesi": HocaKontrolu.Secim.UYGUN_DEGIL,
        "ayni_nusha": HocaKontrolu.Secim.UYGUN_DEGIL,
        "surum": _surum(client, basvuru),
        "islem": "duzeltme_iste",
    }
    for not_metni in ["", "  kısa not  "]:
        yanit = client.post(adres, veri | {"duzeltme_notu": not_metni})
        assert yanit.status_code == 400
        assert "en az 10 karakter" in yanit.context["form"].errors["duzeltme_notu"][0]
        assert not basvuru.hoca_kontrolleri.exists()
    not_metni = "Lütfen kaşeli nüshayı yeniden yükleyin."
    assert client.post(adres, veri | {"duzeltme_notu": not_metni}).url == adres
    basvuru.refresh_from_db()
    assert basvuru.durum == Basvuru.Durum.DUZELTME_BEKLIYOR
    assert basvuru.history.first().history_user == komisyon
    kontrol = basvuru.hoca_kontrolleri.get()
    assert kontrol.duzeltme_notu.startswith(not_metni)
    assert "19. Firma kaşesi" in kontrol.duzeltme_notu
    assert "İmzalı nüsha sistemin ürettiği formla aynı" in kontrol.duzeltme_notu
    assert "20. Yetkili imzası" not in kontrol.duzeltme_notu
    client.force_login(ogrenci)
    sayfa = client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).content.decode()
    for metin in ("Düzeltme notu", not_metni, "Uygun bulunmayan kontroller:"):
        assert metin in sayfa
    assert 'id="hoca-kontrolu"' not in sayfa


def test_yeni_incelemede_eski_kontroller_ve_acik_sekme_kullanilamaz(
    client: Client, basvuru: Basvuru, komisyon: Kullanici, ogrenci: Kullanici
) -> None:
    client.force_login(komisyon)
    adres = _ayrinti(basvuru)
    eski = UYGUN | {"surum": _surum(client, basvuru)}
    assert client.post(adres, eski | {"islem": "kaydet"}).url == adres
    assert client.post(adres, eski | {"islem": "onayla"}).status_code == 409
    eski["surum"] = _surum(client, basvuru)
    assert (
        client.post(
            adres, eski | {"islem": "duzeltme_iste", "duzeltme_notu": "Taramayı yeniden gönderin."}
        ).url
        == adres
    )
    client.force_login(ogrenci)
    assert _yeniden_gonder(client, basvuru) == 302
    client.force_login(komisyon)
    yanit = client.get(adres)
    assert yanit.context["guncel_kontrol"] is None
    assert len(yanit.context["onceki_kontroller"]) == 2
    assert 'id="onayla" disabled' in yanit.content.decode()
    assert client.post(adres, eski | {"islem": "onayla"}).status_code == 409
    assert all(
        m.karar == Karar.BELIRSIZ for m in yanit.context["maddeler"] if m.madde in range(19, 23)
    )


def test_pdf_goruntuleme_yetkisi_ve_kimlik_maskesi(
    client: Client, basvuru: Basvuru, komisyon: Kullanici
) -> None:
    imzali = basvuru.belgeler.get(tur=Belge.Tur.EK1_IMZALI)
    uretilen = basvuru.belgeler.get(tur=Belge.Tur.EK1_URETILEN)
    imzali_url = reverse("belge_indir", args=[imzali.pk]) + "?goruntule=1"
    uretilen_url = reverse("belge_indir", args=[uretilen.pk])
    client.force_login(komisyon)
    sayfa = client.get(_ayrinti(basvuru)).content.decode()
    assert f'<iframe src="{imzali_url}"' in sayfa and f'href="{uretilen_url}"' in sayfa
    assert basvuru.ek1_formu.maskeli_kimlik in sayfa
    assert basvuru.ek1_formu.tc_kimlik not in sayfa
    assert not BelgeErisimKaydi.objects.exists()
    yanit = client.get(imzali_url)
    assert yanit.status_code == 200 and yanit.headers["Content-Type"] == "application/pdf"
    assert yanit.headers["Content-Disposition"] == 'inline; filename="imzali.pdf"'
    assert yanit.headers["X-Frame-Options"] == "SAMEORIGIN"
    assert "no-store" in yanit.headers["Cache-Control"]
    assert b"".join(yanit.streaming_content) == PDF
    assert BelgeErisimKaydi.objects.get().kullanici == komisyon
    assert BelgeErisimKaydi.objects.get().belge == imzali
    client.force_login(Kullanici.objects.create_user("diger@ornek.test"))
    assert client.get(imzali_url).status_code == 404
    client.logout()
    assert client.get(imzali_url).status_code == 404
    assert BelgeErisimKaydi.objects.count() == 1
