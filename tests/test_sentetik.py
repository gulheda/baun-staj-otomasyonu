import json
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path

import pytest
from docx import Document
from docx.oxml.ns import qn
from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import registerFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from staj_denetim.alanlar import BaslikKutusu, Ek1Alanlari
from staj_denetim.dogrulayicilar import tarih_coz, tc_kimlik_hatasi
from staj_denetim.imza_kase import ImzaKaseOkumasi
from staj_denetim.kurallar import firma, model_maddeleri, ogrenci, secimler, tarihler, yetkili
from staj_denetim.pdf_yapisi import kutudaki_yapistirma, pdf_incele
from staj_denetim.sentetik import uret
from staj_denetim.sentetik.gorseller import YAPISTIRMA_BOYUTLARI, pdf_sayfasina_uygula
from staj_denetim.sentetik.varyantlar import donem_varyantlari, varyantlar
from staj_denetim.sonuc import Karar
from staj_denetim.tekrar import tekrar_gruplari


@pytest.fixture(scope="module")
def belgeler(tmp_path_factory: pytest.TempPathFactory) -> list[Path]:
    return uret(len(varyantlar), 1, tmp_path_factory.mktemp("sentetik"))


def _etiket(yol: Path) -> dict:
    return json.loads(yol.with_suffix(".etiket.json").read_text(encoding="utf-8"))


def _docx_gorselleri(yol: Path) -> dict[str, Image.Image]:
    belge = Document(yol)
    gorseller = {}
    for anchor in belge.element.xpath(".//wp:anchor"):
        ad = anchor.find(qn("wp:docPr")).get("descr")
        iliski = anchor.xpath(".//a:blip")[0].get(qn("r:embed"))
        with Image.open(BytesIO(belge.part.related_parts[iliski].blob)) as gorsel:
            gorseller[ad] = gorsel.copy()
    return gorseller


def test_tum_varyantlar_sablona_yazilir(belgeler: list[Path]) -> None:
    assert len(list(belgeler[0].parent.iterdir())) == 2 * len(varyantlar)
    for sira, (yol, varyant) in enumerate(zip(belgeler, varyantlar, strict=True), start=1):
        assert yol.name == f"{sira:03d}.docx"
        etiket = _etiket(yol)
        assert etiket["varyant"] == varyant.ad
        assert etiket["aciklama"]
        alan = Ek1Alanlari.model_validate(etiket["alanlar"])
        belge = Document(yol)
        ogr, yer, yetk, onay = belge.tables
        assert belge.paragraphs[0].text.strip() == alan.sag_ust_ibare
        assert ogr.cell(0, 0).text == "T.C. Kimlik No/ Uyruğu"
        kimlik = " / ".join(deger for deger in (alan.tc_kimlik, alan.uyruk) if deger)
        iletisim = " / ".join(deger for deger in (alan.eposta, alan.telefon) if deger)
        assert tuple(ogr.cell(i, 1).text for i in (0, 1, 3)) == (
            kimlik,
            alan.ad_soyad,
            alan.ogrenci_no,
        )
        assert ogr.cell(3, 3).text == iletisim
        assert tuple(yer.cell(i, 1).text for i in (0, 1, 2, 4, 5, 6)) == (
            alan.firma_adi,
            alan.faaliyet_alani,
            alan.firma_telefonu,
            alan.firma_epostasi,
            alan.calisan_sayisi,
            alan.muhendis_sayisi_alani,
        )
        assert tuple(yer.cell(i, 3).text for i in (0, 1, 2, 3, 5, 6)) == (
            alan.yurt_disi,
            alan.baslangic,
            alan.bitis,
            alan.gun_sayisi_alani,
            alan.cumartesi,
            alan.ucret,
        )
        assert tuple(yetk.cell(i, 1).text for i in range(4)) == (
            alan.yetkili_ad_soyad,
            alan.yetkili_unvan,
            alan.yetkili_eposta,
            alan.yetkili_telefon,
        )
        assert onay.cell(1, 0).paragraphs[-1].text == f"Tarih: {alan.onay_tarihi}            İmza:"
        assert onay.cell(1, 1).paragraphs[0].text == "Adı:"
        baslik = belge.sections[0].header.tables[0]
        baslik_paragrafi = baslik.cell(0, 2).paragraphs[-1]
        assert "".join(t.text for t in baslik_paragrafi._p.xpath(".//w:t")) == alan.baslik_metni
        kutu = alan.baslik_kutusu
        assert tuple(baslik.cell(i, 4).text for i in range(5)) == (
            kutu.dokuman_no,
            kutu.ilk_yayin_tarihi,
            kutu.revizyon_tarihi,
            kutu.revizyon_no,
            kutu.sayfa_no,
        )
        if varyant.bozuk_madde == 25:
            assert baslik.cell(2, 4).paragraphs[0].runs[0].font.name == "Bradley Hand"


def test_etiketler_kural_sonuclariyla_eslesir(belgeler: list[Path]) -> None:
    for yol, varyant in zip(belgeler, varyantlar, strict=True):
        etiket = _etiket(yol)
        a = Ek1Alanlari.model_validate(etiket["alanlar"])
        yukleme = date.fromisoformat(etiket["yukleme_tarihi"])
        sonuclar = (
            model_maddeleri.madde_0(a.sag_ust_ibare, a.baslik_metni),
            ogrenci.madde_1(a.ogrenci_no, date(2026, 12, 22)),
            ogrenci.madde_2(a.ad_soyad),
            ogrenci.madde_3(a.tc_kimlik, a.uyruk),
            ogrenci.madde_4(a.eposta, a.telefon),
            firma.madde_5(a.firma_adi),
            firma.madde_6(a.faaliyet_alani),
            firma.madde_7(a.firma_telefonu, a.firma_kasesi),
            firma.madde_8(a.firma_epostasi, a.firma_kasesi),
            model_maddeleri.madde_9(a.calisan_sayisi, a.calisan_sayisi_deger),
            model_maddeleri.madde_10(
                a.muhendis_sayisi_alani,
                a.muhendis_sayisi_deger,
                a.muhendis_alanlari,
            ),
            secimler.madde_11(a.yurt_disi),
            tarihler.madde_12(a.baslangic, a.bitis),
            secimler.madde_13(a.cumartesi),
            secimler.madde_14(a.ucret),
            yetkili.madde_15(a.yetkili_ad_soyad),
            yetkili.madde_16(a.yetkili_unvan),
            yetkili.madde_17(a.yetkili_eposta, a.yetkili_kasesi),
            yetkili.madde_18(a.yetkili_telefon, a.yetkili_kasesi, a.firma_telefonu, a.firma_kasesi),
            tarihler.madde_21(a.onay_tarihi, yukleme, a.baslangic),
            model_maddeleri.madde_25(a.baslik_kutusu),
            tarihler.madde_26(
                a.baslangic,
                a.bitis,
                a.gun_sayisi_alani,
                a.cumartesi,
                donem_staji=etiket["donem_staji"],
            ),
        )
        beklenen = etiket["beklenen"]
        assert all(beklenen[str(s.madde)] == s.karar for s in sonuclar), varyant.ad
        assert {int(m) for m in beklenen} == {*range(23), 25, 26}
        bozuk = {str(varyant.bozuk_madde)} if varyant.bozuk_madde is not None else set()
        assert {m for m, karar in beklenen.items() if karar == "YANLIS"} == bozuk
        assert set(beklenen.values()) <= {"DOGRU", "YANLIS"}
        if varyant.yabanci_kimlik:
            assert a.tc_kimlik.startswith("99")
            assert tc_kimlik_hatasi(a.tc_kimlik) is None
            assert a.uyruk == ""
        if varyant.bozuk_madde == 21:
            assert tarih_coz(a.baslangic).tarih - yukleme == timedelta(days=14)


def test_ayni_tohum_ayni_icerigi_uretir(belgeler: list[Path], tmp_path: Path) -> None:
    tekrar = uret(len(varyantlar) + 1, 1, tmp_path)
    assert _etiket(tekrar[-1])["varyant"] == "dogru"
    assert _etiket(tekrar[-1])["alanlar"] != _etiket(tekrar[0])["alanlar"]
    for ilk, ikinci in zip(belgeler, tekrar[:-1], strict=True):
        assert ilk.with_suffix(".etiket.json").read_bytes() == (
            ikinci.with_suffix(".etiket.json").read_bytes()
        )
        assert ilk.read_bytes() == ikinci.read_bytes()


def test_gorseller_islaklik_ve_tekrar_senaryolarini_gosterir(belgeler: list[Path]) -> None:
    yapistirma = []
    for yol, varyant in zip(belgeler, varyantlar, strict=True):
        gorseller = _docx_gorselleri(yol)
        etiket = _etiket(yol)
        okuma = ImzaKaseOkumasi.model_validate(etiket["imza_kase"])
        for madde, ad, kutu in (
            (19, "Yetkili kaşesi", okuma.yetkili_kase),
            (20, "Yetkili imzası", okuma.yetkili_imza),
            (22, "Öğrenci imzası", okuma.ogrenci_imza),
        ):
            gorsel = gorseller[ad]
            assert kutu.var
            assert kutu.islak == (varyant.bozuk_madde != madde)
            assert kutu.yapistirilmis_gorunum == (varyant.bozuk_madde == madde)
            if kutu.islak:
                assert gorsel.mode == "RGBA"
                alfa = gorsel.getchannel("A")
                assert alfa.getextrema()[0] == 0
                assert sum(sayi > 0 for sayi in alfa.histogram()) > 20
            else:
                assert gorsel.mode == "RGB"
                renk = (255, 255, 255) if madde == 19 else (160, 205, 133)
                assert gorsel.getpixel((0, 0)) == gorsel.getpixel((gorsel.width - 1, 0)) == renk
            if madde == 19 and kutu.yapistirilmis_gorunum:
                yapistirma.append(gorsel.tobytes())
        assert ("Firma kaşesi" in gorseller) == etiket["alanlar"]["firma_kasesi"]["var"]
    assert len(yapistirma) == 2
    assert yapistirma[0] == yapistirma[1]
    assert _docx_gorselleri(belgeler[0])["Yetkili imzası"].tobytes() != (
        _docx_gorselleri(belgeler[1])["Yetkili imzası"].tobytes()
    )


def test_pdf_gorselleri_katmanlara_islenir(belgeler: list[Path]) -> None:
    # Dönüştürücüye gerek kalmadan yerleştirilmiş görselleri olan PDF'yi oluştur.
    registerFont(TTFont("VeraSentetik", "Vera.ttf"))
    incelemeler = {}
    for yol, varyant in zip(belgeler, varyantlar, strict=True):
        if varyant.ad not in {"dogru", "19_yapistirma", "19_tekrar", "22_yesil_imza"}:
            continue
        gorseller = _docx_gorselleri(yol)
        cikti = BytesIO()
        belge = Canvas(cikti, pagesize=(600, 800))
        belge.setFont("VeraSentetik", 12)
        belge.drawString(100, 400, "İmza/Kaşe")
        belge.drawString(100, 260, "Öğrencinin Onayı")
        kase = varyant.bozuk_madde == 19
        imza = varyant.bozuk_madde == 22
        belge.beginForm("kase")
        belge.drawImage(
            ImageReader(gorseller["Yetkili kaşesi"]),
            0,
            0,
            *(YAPISTIRMA_BOYUTLARI["kase"] if kase else (79, 26)),
            mask="auto",
        )
        belge.endForm()
        belge.saveState()
        belge.translate(120, 365)
        belge.doForm("kase")
        belge.restoreState()
        belge.drawImage(ImageReader(gorseller["Yetkili imzası"]), 200, 360, 66, 23, mask="auto")
        belge.drawImage(
            ImageReader(gorseller["Öğrenci imzası"]),
            100,
            225,
            *(YAPISTIRMA_BOYUTLARI["imza"] if imza else (68, 23)),
            mask="auto",
        )
        belge.save()

        pdf = pdf_sayfasina_uygula(cikti.getvalue(), "kase" if kase else "imza" if imza else None)
        inceleme = pdf_incele(pdf)
        (sayfa,) = inceleme.sayfalar
        assert sayfa.metin_katmani_var and sayfa.tarama_mi
        assert len(sayfa.gomulu_goruntuler) == (2 if kase or imza else 1)
        assert kutudaki_yapistirma(inceleme, "yetkili") is kase
        assert kutudaki_yapistirma(inceleme, "ogrenci") is imza
        incelemeler[varyant.ad] = inceleme

    (grup,) = tekrar_gruplari(incelemeler, esik=0)
    assert {uye.belge_kimligi for uye in grup.uyeler} == {"19_yapistirma", "19_tekrar"}


def test_adet_sinirlari(tmp_path: Path) -> None:
    assert uret(0, 1, tmp_path) == []
    assert not list(tmp_path.iterdir())
    with pytest.raises(ValueError, match="negatif"):
        uret(-1, 1, tmp_path)


def test_yeniden_uretim_eski_ciktilari_temizler(tmp_path: Path) -> None:
    ilk_belgeler = uret(5, 1, tmp_path)
    assert len(ilk_belgeler) == 5
    for yol in ilk_belgeler:
        yol.with_suffix(".pdf").touch()

    diger_adlar = {"notlar.docx", "elle.etiket.json", "ek.pdf", "001.png", "003.pdf.bak"}
    for ad in diger_adlar:
        (tmp_path / ad).write_text("korunacak", encoding="utf-8")
    (tmp_path / "006.pdf").mkdir()

    assert uret(3, 2, tmp_path) == ilk_belgeler[:3]
    assert {yol.name for yol in tmp_path.iterdir()} == diger_adlar | {
        "001.docx",
        "002.docx",
        "003.docx",
        "001.etiket.json",
        "002.etiket.json",
        "003.etiket.json",
        "006.pdf",
    }
    for ad in diger_adlar:
        assert (tmp_path / ad).read_text(encoding="utf-8") == "korunacak"


def test_donem_varyantlari_yalniz_bayrakla_uretilir(tmp_path: Path) -> None:
    varsayilan = uret(len(varyantlar), 1, tmp_path / "varsayilan")
    assert not any(_etiket(yol)["donem_staji"] for yol in varsayilan)
    tum = uret(len(varyantlar) + len(donem_varyantlari), 1, tmp_path / "donem", donem=True)
    for yol, varyant in zip(tum[len(varyantlar) :], donem_varyantlari, strict=True):
        etiket = _etiket(yol)
        assert etiket["varyant"] == varyant.ad and etiket["donem_staji"] is True
        a = etiket["alanlar"]
        assert etiket["staj_gunleri"] == list(varyant.staj_gunleri)
        karar = tarihler.madde_26(
            a["baslangic"],
            a["bitis"],
            a["gun_sayisi_alani"],
            a["cumartesi"],
            donem_staji=True,
            staj_gunleri=etiket["staj_gunleri"],
        ).karar
        assert etiket["beklenen"]["26"] == karar
        assert karar == ("YANLIS" if varyant.bozuk_madde == 26 else "DOGRU")
        sifir = model_maddeleri.madde_0(a["sag_ust_ibare"], a["baslik_metni"], donem_staji=True)
        assert etiket["beklenen"]["0"] == sifir.karar
        assert sifir.karar == ("YANLIS" if varyant.bozuk_madde == 0 else "DOGRU")
        kutu = BaslikKutusu.model_validate(a["baslik_kutusu"])
        assert model_maddeleri.madde_25(kutu, donem_staji=True).karar is Karar.DOGRU
        docx = Document(yol)
        assert docx.paragraphs[0].text.strip() == a["sag_ust_ibare"]
        gunler = docx.tables[3]
        assert [c.text for c in gunler.rows[0].cells][0] == "Pazartesi"
        assert [i for i, c in enumerate(gunler.rows[1].cells) if c.text == "X"] == list(
            varyant.staj_gunleri
        )
