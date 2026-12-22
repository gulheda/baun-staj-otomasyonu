from io import BytesIO

from PIL import Image, ImageDraw
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from staj_denetim.pdf_yapisi import PdfIncelemesi, pdf_incele
from staj_denetim.tekrar import GoruntuKonumu, tekrar_gruplari


def _kase() -> Image.Image:
    resim = Image.new("RGB", (200, 100), "white")
    cizim = ImageDraw.Draw(resim)
    cizim.rectangle((4, 4, 195, 95), outline="navy", width=5)
    cizim.ellipse((10, 15, 80, 85), fill="navy")
    cizim.line((90, 30, 175, 30), fill="navy", width=8)
    return resim


def _belge(*resimler: Image.Image, tarama: bool = False) -> PdfIncelemesi:
    cikti = BytesIO()
    belge = Canvas(cikti, pagesize=(600, 800))
    if tarama:
        belge.drawImage(ImageReader(_kase()), 0, 0, 600, 800)
    for i, resim in enumerate(resimler):
        belge.drawImage(ImageReader(resim), 100, 100 + i * 120, 100, 50)
    belge.save()
    return pdf_incele(cikti.getvalue())


def test_ayni_kase_tek_grup_taramalar_haric() -> None:
    ilk = _belge(_kase(), tarama=True)
    ikinci = _belge(_kase())
    a = ilk.sayfalar[0].gomulu_goruntuler[1]
    b = ikinci.sayfalar[0].gomulu_goruntuler[0]
    assert a.sha256 == b.sha256
    (grup,) = tekrar_gruplari({"04": ilk, "15": ikinci, "tarama": _belge(tarama=True)})
    assert grup.uyeler == (GoruntuKonumu("04", 0, 1), GoruntuKonumu("15", 0, 0))


def test_boyutu_degisen_kase_dhash_ile_eslesir() -> None:
    ilk = _belge(_kase())
    ikinci = _belge(_kase().resize((180, 90)))
    a = ilk.sayfalar[0].gomulu_goruntuler[0]
    b = ikinci.sayfalar[0].gomulu_goruntuler[0]
    assert a.sha256 != b.sha256
    uzaklik = (a.dhash ^ b.dhash).bit_count()
    assert 0 < uzaklik <= 6
    belgeler = {"a": ilk, "b": ikinci}
    assert len(tekrar_gruplari(belgeler)) == 1
    assert len(tekrar_gruplari(belgeler, esik=uzaklik)) == 1
    assert not tekrar_gruplari(belgeler, esik=uzaklik - 1)


def test_farkli_kaseler_ve_belge_ici_tekrar_gruplanmaz() -> None:
    farkli = Image.new("RGB", (200, 100), "white")
    ImageDraw.Draw(farkli).polygon([(100, 95), (145, 5), (190, 95)], fill="blue")
    assert not tekrar_gruplari({"a": _belge(_kase(), _kase()), "b": _belge(farkli)})


def test_uc_belge_tek_grupta() -> None:
    belgeler = {kimlik: _belge(_kase()) for kimlik in ("c", "a", "b")}
    (grup,) = tekrar_gruplari(belgeler)
    assert [uye.belge_kimligi for uye in grup.uyeler] == ["a", "b", "c"]
