"""W-21: dönem stajı (EK-1A) — form, belge, büro Excel'i ve öğrenci ekranı."""

from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest
from basvurular import buro, denetim
from basvurular.models import Basvuru, Belge, DenetimIsi, Kullanici
from basvurular.ogrenci_masa import ogrenci_masasi
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from docx import Document
from docx.oxml.ns import qn
from test_basvuru_belgeleri import PDF, _yukle
from test_ek1_formu import _GIRDI

from staj_denetim.sonuc import Karar

pytestmark = pytest.mark.django_db
# 02.11–16.12.2026, Pazartesi/Çarşamba/Cuma: 20 staj günü, güz yarıyılı içinde.
_DONEM = _GIRDI | {
    "baslangic": "2026-11-02",
    "bitis": "2026-12-16",
    "staj_gunleri": ["0", "2", "4"],
    "ders_yok_beyani": "on",
    "cumartesi": "H",
}


@pytest.fixture
def donem(
    client: Client,
    ogrenci: Kullanici,
    settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    bugunu_sabitle,
) -> Basvuru:
    bugunu_sabitle(2026, 10, 1)  # K-30: 02.11 başlangıcı için son gün 10.10.
    settings.MEDIA_ROOT = tmp_path
    monkeypatch.setattr(denetim, "_istemciyi_olustur", lambda: pytest.fail("Model çağrıldı"))
    monkeypatch.setattr(denetim, "pdf_donustur", Mock(return_value=None))
    client.force_login(ogrenci)
    yanit = client.post(reverse("basvuru_yeni"), {"staj_turu": Basvuru.StajTuru.DONEM})
    basvuru = Basvuru.objects.get(ogrenci=ogrenci)
    assert basvuru.staj_turu == Basvuru.StajTuru.DONEM
    assert yanit.url == reverse("ek1_formu", args=[basvuru.pk])
    return basvuru


def _adres(basvuru: Basvuru) -> str:
    return reverse("ek1_formu", args=[basvuru.pk])


def test_formda_staj_gunleri_ve_beyan(client: Client, donem: Basvuru) -> None:
    sayfa = client.get(_adres(donem)).content.decode()
    assert "<h1>EK-1A formu</h1>" in sayfa
    assert sayfa.count('name="staj_gunleri"') == 6
    assert "Cumartesi" in sayfa and 'name="ders_yok_beyani"' in sayfa

    iki_gun = client.post(_adres(donem), _DONEM | {"staj_gunleri": ["1", "3"]})
    assert "haftada en az 3 gün" in iki_gun.context["form"].errors["staj_gunleri"][0]
    beyansiz = {k: v for k, v in _DONEM.items() if k != "ders_yok_beyani"}
    form = client.post(_adres(donem), beyansiz).context["form"]
    assert form.errors["ders_yok_beyani"] == ["Dönem stajında bu beyanı işaretlemeniz gerekir."]
    assert not DenetimIsi.objects.exists()

    yanit = client.post(_adres(donem), _DONEM | {"islem": "kontrol"})
    assert not yanit.context["form"].errors, yanit.context["form"].errors
    maddeler = {m.madde: m for m in yanit.context["maddeler"]}
    assert maddeler[26].karar is Karar.DOGRU
    assert maddeler[26].kanit["staj_gunleri"] == [0, 2, 4]
    assert "EK-1A'yı oluştur" in yanit.content.decode()
    donem.ek1_formu.refresh_from_db()
    assert donem.ek1_formu.staj_gunleri == [0, 2, 4] and donem.ek1_formu.ders_yok_beyani


def test_secili_gunlere_gore_sure_denetlenir(client: Client, donem: Basvuru) -> None:
    # Bitiş 04.12: seçili günlerde 15 staj günü.
    yanit = client.post(_adres(donem), _DONEM | {"bitis": "2026-12-04", "islem": "olustur"})
    assert any("Madde 26" in hata for hata in yanit.context["form"].errors["bitis"])
    assert not DenetimIsi.objects.exists()


def test_ek1a_belgesi_uretilir(client: Client, donem: Basvuru) -> None:
    assert client.post(_adres(donem), _DONEM | {"islem": "olustur"}).status_code == 302
    call_command("denetim_iscisi", "--bir-kez")
    belge = donem.belgeler.get(tur=Belge.Tur.EK1_URETILEN, etkin=True)
    assert belge.ozgun_ad == "EK-1A.docx"
    with belge.dosya.open("rb") as dosya:
        docx = Document(BytesIO(dosya.read()))
    assert docx.paragraphs[0].text.strip() == "EK-1A"
    basliklar = docx.sections[0].header._element.iter(qn("w:t"))
    baslik = "".join(dict.fromkeys(t.text for t in basliklar))
    assert "(Dönem İçi)" in baslik and "Yaz stajı" not in baslik
    kutu = docx.sections[0].header.tables[0]
    assert [kutu.cell(i, 4).text for i in range(5)] == [
        "KDYS.FR.0398", "10.11.2025", "", "00", "1/1",
    ]
    govde = [p.text for p in docx.paragraphs]
    assert "DÖNEM İÇİ STAJLARDA STAJ GÜNLERİNİ İŞARETLEYİNİZ (Madde 6-c)" in govde
    ogrenci, firma, yetkili, gunler, onay = docx.tables
    assert [c.text for c in gunler.rows[0].cells] == [
        "Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi",
    ]
    assert [c.text for c in gunler.rows[1].cells] == ["X", "", "X", "", "X", ""]
    assert firma.cell(1, 3).text == "02.11.2026" and firma.cell(3, 3).text == "20 gün"
    assert yetkili.cell(0, 1).text == _GIRDI["yetkili_ad_soyad"]
    assert onay.cell(1, 0).paragraphs[-1].text.split() == ["Tarih:", "İmza:"]


def test_tur_degisince_eski_belge_gecersizlesir(
    client: Client, donem: Basvuru, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(denetim, "pdf_donustur", Mock(return_value=PDF))
    client.post(_adres(donem), _DONEM | {"islem": "olustur"})
    call_command("denetim_iscisi", "--bir-kez")
    assert donem.belgeler.filter(tur=Belge.Tur.EK1_URETILEN, etkin=True).exists()
    duzenle = reverse("basvuru_duzenle", args=[donem.pk])
    assert client.post(duzenle, {"staj_turu": Basvuru.StajTuru.ZORUNLU_1}).status_code == 302
    assert not donem.belgeler.filter(tur=Belge.Tur.EK1_URETILEN, etkin=True).exists()
    # Yaz stajında gün alanları formdan kalkar; belge yeniden EK-1 olur.
    sayfa = client.get(_adres(donem)).content.decode()
    assert 'name="staj_gunleri"' not in sayfa and "EK-1A" not in sayfa


def test_buro_exceli_ve_ogrenci_masasi(client: Client, donem: Basvuru) -> None:
    client.post(_adres(donem), _DONEM | {"islem": "olustur"})
    call_command("denetim_iscisi", "--bir-kez")
    donem.refresh_from_db()
    (satir,) = buro._excel_satirlari([donem])
    assert satir[7] == "Dönem stajı" and satir[10] == 20  # yalnız Pzt/Çar/Cum sayılır

    masa = ogrenci_masasi(donem)
    assert masa["baslik"] == "EK-1A'nı imzalat ve yükle"
    assert masa["eylem"]["ikinci"][0]["etiket"] == "EK-1A'yı indir (DOCX)"
    assert masa["sahne"]["ek1"]["ek"] == "EK-1A"
    assert masa["sahne"]["ek1"]["gunler"] == "Pzt · Çar · Cum"
    assert masa["sahne"]["ek1"]["gun"] == "20"
    assert '<span class="bitisik">EK-1A&#x27;nı</span> <em>imzalat ve yükle</em>' in client.get(
        reverse("basvuru_ayrinti", args=[donem.pk])
    ).content.decode()


def test_gun_secilmezse_form_hatasi(client: Client, donem: Basvuru) -> None:
    form = client.post(_adres(donem), _DONEM | {"staj_gunleri": []}).context["form"]
    assert form.errors["staj_gunleri"] == ["Dönem stajında haftada en az 3 gün işaretleyin."]


@pytest.mark.parametrize(
    ("gunler", "cumartesi"), [(["0", "2", "5"], "H"), (["0", "2", "4"], "E"), (["0", "2", "5"], "")]
)
def test_cumartesi_kutusu_ile_secim_celismez(
    client: Client, donem: Basvuru, gunler: list[str], cumartesi: str
) -> None:
    yanit = client.post(
        _adres(donem), _DONEM | {"staj_gunleri": gunler, "cumartesi": cumartesi, "islem": "olustur"}
    )
    assert "Cumartesi işaretliyse Evet" in yanit.context["form"].errors["cumartesi"][0]
    assert not DenetimIsi.objects.exists()
    # Tutarlı seçim kabul edilir (cumartesi K-07 gereği yine komisyon onayına kadar sayılmaz).
    cmt = {"staj_gunleri": ["0", "2", "5"], "cumartesi": "E"}
    tutarli = client.post(_adres(donem), _DONEM | cmt)
    assert "cumartesi" not in tutarli.context["form"].errors


def test_ayrinti_ve_hoca_notu(client: Client, donem: Basvuru) -> None:
    client.post(_adres(donem), _DONEM | {"islem": "olustur"})
    call_command("denetim_iscisi", "--bir-kez")
    ayrinti = client.get(reverse("basvuru_ayrinti", args=[donem.pk])).content.decode()
    assert "EK-1A formunu aç" in ayrinti
    yanit = client.post(reverse("basvuru_gonder", args=[donem.pk]), {"aydinlatma_okundu": "on"})
    assert "İmzalı EK-1A nüshasını PDF olarak yükleyin." in yanit.content.decode()

    # Hocanın notu kullanıcı metnidir: "EK-1" geçse de değiştirilmez.
    kontrol = Mock(
        duzeltme_notu="EK-1'i yeniden imzalatın.", olusturma=donem.olusturma, maddeler={}
    )
    Basvuru.objects.filter(pk=donem.pk).update(durum=Basvuru.Durum.DUZELTME_BEKLIYOR)
    donem.refresh_from_db()
    masa = ogrenci_masasi(donem, kontrol)
    assert masa["not_metni"] == "EK-1'i yeniden imzalatın."
    assert masa["baslik"] == "Komisyon bir düzeltme istedi"
    assert masa["sahne"]["hayalet"] == "İmzalı EK-1A"


def _gonder(client: Client, basvuru: Basvuru, veri: dict[str, object]) -> object:
    """Formu oluştur, imzalı nüshayı yükle, gönder."""
    client.force_login(basvuru.ogrenci)
    assert client.post(_adres(basvuru), veri | {"islem": "olustur"}).status_code == 302
    call_command("denetim_iscisi", "--bir-kez")
    assert _yukle(client, basvuru, Belge.Tur.EK1_IMZALI, "imzali.pdf", PDF).status_code == 302
    if not basvuru.belgeler.filter(tur=Belge.Tur.DERS_PROGRAMI, etkin=True).exists():
        assert _yukle(client, basvuru, Belge.Tur.DERS_PROGRAMI, "ders.pdf", PDF).status_code == 302
    return client.post(
        reverse("basvuru_gonder", args=[basvuru.pk]), {"aydinlatma_okundu": "on"}
    )


def _duzeltmeye_dondur(basvuru: Basvuru, komisyon: Kullanici) -> None:
    basvuru.refresh_from_db()
    basvuru.duzeltme_iste(komisyon)
    basvuru.save(update_fields=["durum"])


def test_duzeltme_sonrasi_sure_ilk_gonderime_gore(
    client: Client,
    donem: Basvuru,
    komisyon: Kullanici,
    monkeypatch: pytest.MonkeyPatch,
    bugunu_sabitle,
) -> None:
    monkeypatch.setattr(denetim, "pdf_donustur", Mock(return_value=PDF))
    bugunu_sabitle(2026, 10, 5)
    hafta_sonra = _DONEM | {"baslangic": "2026-11-09", "bitis": "2026-12-23"}
    assert _gonder(client, donem, hafta_sonra).status_code == 302
    _duzeltmeye_dondur(donem, komisyon)

    bugunu_sabitle(2026, 10, 20)  # Son gün (10.10) geçti.
    duzeltilmis = hafta_sonra | {"firma_adi": "Düzeltilmiş AŞ"}
    assert _gonder(client, donem, duzeltilmis).status_code == 302
    donem.refresh_from_db()
    assert donem.durum == Basvuru.Durum.INCELEMEDE
    belge = donem.belgeler.get(tur=Belge.Tur.EK1_URETILEN, etkin=True)
    assert belge.ozgun_ad == "EK-1A.pdf"

    # Başlangıç geriye çekilince süre bugüne göre: ilk gönderim (05.10) kurtarmaz.
    _duzeltmeye_dondur(donem, komisyon)
    client.force_login(donem.ogrenci)
    form = client.post(_adres(donem), _DONEM | {"islem": "olustur"}).context["form"]
    (hata,) = form.errors["baslangic"]
    assert "10.10.2026" in hata


def test_basvuru_suresi_gecince_gonderilemez(
    client: Client, donem: Basvuru, monkeypatch: pytest.MonkeyPatch, bugunu_sabitle
) -> None:
    # Son gün (10.10) form oluşturulur; 11.10'da ne yeniden oluşturulur ne gönderilir.
    monkeypatch.setattr(denetim, "pdf_donustur", Mock(return_value=PDF))
    bugunu_sabitle(2026, 10, 10)
    assert client.post(_adres(donem), _DONEM | {"islem": "olustur"}).status_code == 302
    call_command("denetim_iscisi", "--bir-kez")
    assert _yukle(client, donem, Belge.Tur.EK1_IMZALI, "imzali.pdf", PDF).status_code == 302

    bugunu_sabitle(2026, 10, 11)
    client.force_login(donem.ogrenci)
    form = client.post(_adres(donem), _DONEM | {"islem": "olustur"}).context["form"]
    (hata,) = form.errors["baslangic"]
    assert hata.startswith("Madde 21 — ") and "10.10.2026" in hata and "En az" not in hata
    gonder = reverse("basvuru_gonder", args=[donem.pk])
    assert client.post(gonder, {"aydinlatma_okundu": "on"}).status_code == 400
    donem.refresh_from_db()
    assert donem.durum == Basvuru.Durum.TASLAK
