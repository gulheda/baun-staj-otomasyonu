from io import BytesIO

import pytest
from PIL import Image, ImageDraw
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import registerFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from staj_denetim.pdf_yapisi import kutudaki_yapistirma, pdf_incele, sayfa_goruntusu
from staj_denetim.tekrar import tekrar_gruplari


def _pdf(
    *,
    metin: bool = True,
    tarama_eni: int = 0,
    konum: tuple[int, int] | None = None,
    ogrenci_konumu: tuple[int, int] = (120, 320),
) -> bytes:
    cikti = BytesIO()
    sayfa = Canvas(cikti, pagesize=(600, 800))
    if tarama_eni:
        tarama = ImageReader(Image.new("RGB", (300, 400), "white"))
        sayfa.drawImage(tarama, 0, 0, tarama_eni, 800)
    if metin:
        registerFont(TTFont("Vera", "Vera.ttf"))
        sayfa.setFont("Vera", 12)
        sayfa.drawString(120, 400, "İmza/Kaşe")
        sayfa.drawString(*ogrenci_konumu, "Öğrencinin Onayı")
    if konum:
        resim = ImageReader(Image.new("RGB", (200, 80), "blue"))
        sayfa.drawImage(resim, *konum, 100, 40)
    sayfa.save()
    return cikti.getvalue()


@pytest.mark.parametrize(("en", "tarama"), [(600, True), (540, True), (539, False)])
def test_tarama_esigi_ve_metinsiz_sayfa(en: int, tarama: bool) -> None:
    inceleme = pdf_incele(_pdf(metin=False, tarama_eni=en))
    (sayfa,) = inceleme.sayfalar
    assert sayfa.tarama_mi is tarama
    assert not sayfa.metin_katmani_var
    assert not sayfa.etiket_konumlari
    assert kutudaki_yapistirma(inceleme, "yetkili") is None
    assert kutudaki_yapistirma(inceleme, "ogrenci") is None


def test_kirpilan_sayfanin_gorunen_alanini_kaplayan_tarama() -> None:
    cikti = BytesIO()
    belge = Canvas(cikti, pagesize=(600, 800), cropBox=(60, 100, 460, 700))
    belge.drawImage(ImageReader(Image.new("RGB", (200, 300), "white")), 60, 100, 400, 600)
    belge.setFont("Helvetica", 12)
    belge.drawString(120, 400, "Imza/Kase")
    belge.save()
    (sayfa,) = pdf_incele(cikti.getvalue()).sayfalar
    assert sayfa.tarama_mi
    assert sayfa.gomulu_goruntuler[0].bbox == pytest.approx((0, 0, 1, 1))
    assert sayfa.etiket_konumlari["İmza/Kaşe"][0] == pytest.approx(60 / 400)


def test_ayni_siyah_katmanli_farkli_maskeli_kaseler_gruplanmaz() -> None:
    belgeler = {}
    for ad, x in (("sol", 10), ("sag", 110)):
        kase = Image.new("RGBA", (200, 100), (0, 0, 0, 0))
        ImageDraw.Draw(kase).ellipse((x, 10, x + 80, 90), fill="black")
        cikti = BytesIO()
        belge = Canvas(cikti, pagesize=(600, 800))
        belge.drawImage(ImageReader(kase), 120, 350, 100, 50, mask="auto")
        belge.save()
        belgeler[ad] = pdf_incele(cikti.getvalue())

    sol, sag = (b.sayfalar[0].gomulu_goruntuler[0] for b in belgeler.values())
    assert sol.sha256 != sag.sha256
    assert (sol.dhash ^ sag.dhash).bit_count() > 6
    assert not tekrar_gruplari(belgeler)


def test_gomulu_goruntu_ve_etiket_konumlari() -> None:
    inceleme = pdf_incele(_pdf(konum=(120, 352)))
    (sayfa,) = inceleme.sayfalar
    assert sayfa.metin_katmani_var
    assert not sayfa.tarama_mi
    assert set(sayfa.etiket_konumlari) == {"İmza/Kaşe", "Öğrencinin Onayı"}
    sol, ust, sag, alt = sayfa.etiket_konumlari["İmza/Kaşe"]
    assert sol == pytest.approx(0.2)
    assert sol < sag < 1
    assert ust < 0.5 < alt
    (resim,) = sayfa.gomulu_goruntuler
    assert resim.bbox == pytest.approx((0.2, 0.51, 220 / 600, 0.56))
    assert resim.piksel_boyutu == (200, 80)
    assert resim.etkin_dpi == pytest.approx((144, 144))
    assert len(bytes.fromhex(resim.sha256)) == 32
    assert 0 <= resim.dhash < 2**64
    assert kutudaki_yapistirma(inceleme, "yetkili") is True
    assert kutudaki_yapistirma(inceleme, "ogrenci") is False


@pytest.mark.parametrize(
    ("konum", "yetkili", "ogrenci"),
    [
        (None, False, False),
        ((120, 395), True, False),  # Etiketle çakışıyor.
        ((120, 275), False, True),  # İlk etiketin altında ikinci kutu başlıyor.
        ((300, 350), True, False),  # Etiketin sağında, aynı kutuda.
        ((120, 50), False, False),  # İki kutunun da dışında.
    ],
)
def test_kutular_ayri_degerlendirilir(
    konum: tuple[int, int] | None, yetkili: bool, ogrenci: bool
) -> None:
    inceleme = pdf_incele(_pdf(konum=konum))
    assert kutudaki_yapistirma(inceleme, "yetkili") is yetkili
    assert kutudaki_yapistirma(inceleme, "ogrenci") is ogrenci


@pytest.mark.parametrize("x", [220, 360])
def test_ayni_satirdaki_sonraki_etiket_kutuyu_sinirlar(x: int) -> None:
    inceleme = pdf_incele(_pdf(konum=(x, 350), ogrenci_konumu=(360, 400)))
    assert kutudaki_yapistirma(inceleme, "yetkili") is (x == 220)
    assert kutudaki_yapistirma(inceleme, "ogrenci") is (x == 360)


def test_taramada_yalniz_ek_goruntu_yapistirma_sayilir() -> None:
    inceleme = pdf_incele(_pdf(tarama_eni=600, konum=(120, 352)))
    assert inceleme.sayfalar[0].tarama_mi
    assert kutudaki_yapistirma(inceleme, "yetkili") is True
    assert kutudaki_yapistirma(inceleme, "ogrenci") is False


def test_dondurulmus_sayfada_pdf_form_nesnesinin_konumu() -> None:
    cikti = BytesIO()
    belge = Canvas(cikti, pagesize=(600, 800))
    belge.setPageRotation(90)
    belge.beginForm("kase")
    belge.drawImage(ImageReader(Image.new("RGB", (40, 50), "blue")), 0, 0, 100, 80)
    belge.endForm()
    belge.translate(120, 100)
    belge.doForm("kase")
    belge.save()
    (resim,) = pdf_incele(cikti.getvalue()).sayfalar[0].gomulu_goruntuler
    assert resim.bbox == pytest.approx((100 / 600, 120 / 800, 180 / 600, 220 / 800))
    assert resim.etkin_dpi == pytest.approx((28.8, 45))


def test_sayfa_goruntusu_png_ve_sayfa_secimi() -> None:
    cikti = BytesIO()
    belge = Canvas(cikti, pagesize=(144, 72))
    belge.showPage()
    belge.setPageSize((72, 216))
    belge.showPage()
    belge.save()
    pdf = cikti.getvalue()
    assert len(pdf_incele(pdf).sayfalar) == 2
    with Image.open(BytesIO(sayfa_goruntusu(pdf))) as ilk:
        assert ilk.format == "PNG"
        assert ilk.size == (400, 200)
    with Image.open(BytesIO(sayfa_goruntusu(pdf, sayfa=1, dpi=144))) as ikinci:
        assert ikinci.size == (144, 432)
