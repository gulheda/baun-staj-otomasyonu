"""K-29: Yaz stajı 1, Yaz stajı 2 ve Dönem stajı."""

import re
from pathlib import Path

import pytest
from basvurular import aktar, buro, denetim
from basvurular.models import Basvuru, Kullanici
from django.test import Client
from django.urls import reverse
from test_buro import _basvuru, _ek1_formu
from test_ek1_formu import _GIRDI

pytestmark = pytest.mark.django_db
_ETIKETLER = ("Yaz stajı 1", "Yaz stajı 2", "Dönem stajı")
_KOK = Path(__file__).resolve().parents[2]


def test_uc_secenek_formda_ve_suzgecte(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    eski = Basvuru.objects.create(
        ogrenci=ogrenci, staj_turu="ZORUNLU_1", durum=Basvuru.Durum.INCELEMEDE
    )
    assert [etiket for _, etiket in Basvuru.StajTuru.choices] == list(_ETIKETLER)

    client.force_login(ogrenci)
    yeni = client.get(reverse("basvuru_yeni")).text
    assert "Yaz stajı 1" in yeni and "Yaz stajı 2" in yeni
    # EK-1A görevine kadar öğrenci dönem stajı seçemez.
    assert "Dönem stajı" not in yeni and 'value="DONEM"' not in yeni
    yanit = client.post(reverse("basvuru_yeni"), {"staj_turu": Basvuru.StajTuru.DONEM})
    assert yanit.status_code == 200 and yanit.context["form"].errors["staj_turu"]
    assert not Basvuru.objects.filter(staj_turu=Basvuru.StajTuru.DONEM).exists()

    client.force_login(komisyon)
    liste = client.get(reverse("komisyon")).text
    assert all(f">{etiket}</option>" in liste for etiket in _ETIKETLER)
    assert eski.get_staj_turu_display() == "Yaz stajı 1"
    assert 'data-etiket="Staj türü">Yaz stajı 1</td>' in liste
    donem = client.get(reverse("komisyon"), {"staj_turu": "DONEM"}).context["basvurular"]
    assert list(donem) == []


def test_donem_staji_tarihi_donem_penceresine_gore_denetlenir(
    client: Client, ogrenci: Kullanici, settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings.MEDIA_ROOT = tmp_path
    monkeypatch.setattr(denetim, "_istemciyi_olustur", lambda: pytest.fail("Model çağrıldı"))
    client.force_login(ogrenci)
    # Öğrenci formu DONEM'i kabul etmez; kural yolu için kayıt doğrudan açılır.
    basvuru = Basvuru.objects.create(ogrenci=ogrenci, staj_turu=Basvuru.StajTuru.DONEM)
    url = reverse("ek1_formu", args=[basvuru.pk])

    yaz_tarihi = client.post(url, _GIRDI).context["form"]
    assert any("Madde 26" in hata for hata in yaz_tarihi.errors.get("bitis", []))

    donem_tarihi = _GIRDI | {"baslangic": "2026-11-02", "bitis": "2026-11-27"}
    form = client.post(url, donem_tarihi).context["form"]
    assert not form.errors, form.errors


def test_buro_ve_aktarim_excelinde_yeni_etiketler(ogrenci: Kullanici) -> None:
    yaz = _basvuru(ogrenci, tur=Basvuru.StajTuru.ZORUNLU_2)
    donem = _basvuru(ogrenci, tur=Basvuru.StajTuru.DONEM)
    for basvuru in (yaz, donem):
        _ek1_formu(basvuru)
    basvurular = list(Basvuru.objects.select_related("ek1_formu").order_by("pk"))
    assert [satir[7] for satir in buro._excel_satirlari(basvurular)] == [
        "Yaz stajı 2", "Dönem stajı",
    ]
    for basvuru in basvurular:
        basvuru.tamamlanma_tarihi = None
    assert [satir[3] for satir in aktar._excel_satirlari(basvurular)] == [
        "Yaz stajı 2", "Dönem stajı",
    ]


def test_arayuzde_zorunlu_staj_1_2_metni_kalmaz() -> None:
    desen = re.compile(r"zorunlu\s+staj\s*[12]", re.IGNORECASE)
    dosyalar = [
        yol
        for klasor in ("web", "src")
        for yol in (_KOK / klasor).rglob("*")
        if yol.suffix in {".py", ".html", ".js", ".txt", ".yaml"} and "migrations" not in yol.parts
    ]
    assert dosyalar
    bulunan = [str(yol) for yol in dosyalar if desen.search(yol.read_text(encoding="utf-8"))]
    assert not bulunan
