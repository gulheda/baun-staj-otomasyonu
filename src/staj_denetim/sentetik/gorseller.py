"""Sentetik mürekkep görselleri ve PDF sayfasına uygulanmaları."""

from contextlib import ExitStack, closing
from dataclasses import dataclass
from io import BytesIO
from math import hypot, sin
from random import Random
from typing import Literal

import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from pypdfium2.raw import FPDF_PAGEOBJ_IMAGE

from staj_denetim.pdf_yapisi import sayfa_goruntusu

type Nokta = tuple[float, float]
type Zemin = Literal["beyaz", "yesil"]
type Yapistirma = Literal["kase", "imza"]

# Word ve LibreOffice bazı görüntüleri yeniden örnekler. PDF'de yapıştırılan
# görseli, DOCX'te verilen ve diğer görsellerden farklı olan punto boyutuyla bul.
YAPISTIRMA_BOYUTLARI: dict[Yapistirma, tuple[int, int]] = {"kase": (82, 27), "imza": (72, 25)}


def _murekkep(
    maske: Image.Image, renk: tuple[int, int, int], rastgele: Random, zemin: Zemin | None
) -> Image.Image:
    if zemin is None:
        maske = maske.filter(ImageFilter.GaussianBlur(0.75))
        # Kâğıt dokusu, mürekkep yoğunluğunu dolu bölgelerde de değiştirir.
        alfa = bytes(
            int(piksel * rastgele.uniform(0.47, 1)) if piksel else 0 for piksel in maske.tobytes()
        )
        maske = Image.frombytes("L", maske.size, alfa)
        sonuc = Image.new("RGBA", maske.size, renk)
        sonuc.putalpha(maske)
        return sonuc

    arka_plan = "white" if zemin == "beyaz" else "#a0cd85"
    sonuc = Image.new("RGB", maske.size, arka_plan)
    sonuc.paste(renk, (0, 0, *maske.size), maske)
    return sonuc


def _bezier(bas: Nokta, kontrol_1: Nokta, kontrol_2: Nokta, son: Nokta, t: float) -> Nokta:
    k = 1 - t
    x, y = (
        k**3 * a + 3 * k**2 * t * b + 3 * k * t**2 * c + t**3 * d
        for a, b, c, d in zip(bas, kontrol_1, kontrol_2, son, strict=True)
    )
    return x, y


def imza_goruntusu(rastgele: Random, *, zemin: Zemin | None = None) -> Image.Image:
    """Rastgele denetim noktalarıyla, bir kişinin imzasını taklit etmeyen çizgiler üretir."""
    maske = Image.new("L", (320, 108))
    cizim = ImageDraw.Draw(maske)
    bas: Nokta = (20, 80)
    for i in range(5):
        x = 45 + 48 * i
        son = (x + 22, rastgele.randint(53, 80))
        kontrol_1 = (x + 36, rastgele.randint(2, 35))
        kontrol_2 = (x - 26, rastgele.randint(78, 113))
        for adim in range(61):
            t = adim / 60
            px, py = _bezier(bas, kontrol_1, kontrol_2, son, t)
            basinc = sin(t * 3.14)
            yaricap = 2 + 1.8 * basinc if zemin is None else 2.8
            koyuluk = int(152 + 95 * basinc) if zemin is None else 255
            cizim.ellipse((px - yaricap, py - yaricap, px + yaricap, py + yaricap), fill=koyuluk)
        bas = son
    cizim.line((25, 91, 293, rastgele.randint(67, 91)), fill=208, width=3)
    renk = rastgele.choice(((23, 42, 112), (61, 27, 99)))
    return _murekkep(maske, renk, rastgele, zemin)


def kase_goruntusu(
    satirlar: list[str], rastgele: Random, *, zemin: Zemin | None = None
) -> Image.Image:
    """Firma adı veya yetkili adı ve unvanıyla dikdörtgen kaşe üretir."""
    maske = Image.new("L", (340, 112))
    cizim = ImageDraw.Draw(maske)
    cizim.rectangle((12, 10, 327, 100), outline=245, width=5)
    for sira, metin in enumerate(satirlar):
        y = 55 + (sira - (len(satirlar) - 1) / 2) * 31
        font = ImageFont.load_default(size=30 if sira == 0 else 26)
        cizim.text((170, y), metin, anchor="mm", font=font, fill=255)
    if zemin is None:
        maske = maske.rotate(rastgele.uniform(-4, 4), Image.Resampling.BICUBIC)
    renk = rastgele.choice(((24, 57, 142), (80, 40, 124)))
    return _murekkep(maske, renk, rastgele, zemin)


@dataclass(frozen=True)
class _AyriGoruntu:
    nesne: pdfium.PdfImage
    matris: pdfium.PdfMatrix


def _sayfa_matrisi(nesne: pdfium.PdfImage) -> pdfium.PdfMatrix:
    matris = nesne.get_matrix()
    form = nesne.container
    while form is not None:
        matris = matris.multiply(form.get_matrix())
        form = form.container
    return matris


def pdf_sayfasina_uygula(pdf: bytes, yapistirma: Yapistirma | None = None) -> bytes:
    """Dönüştürülen PDF'de ıslak görselleri sayfayla birleştirir.

    Kutuları bulmak için metin katmanını korur. Yapıştırılan görsel, tarama
    katmanının üstünde bağımsız kalır ve tekrar denetiminde kullanılabilir.
    """
    with pdfium.PdfDocument(pdf) as belge, ExitStack() as kaynaklar:
        sayfalar = [kaynaklar.enter_context(closing(belge[sira])) for sira in range(len(belge))]
        ayri: dict[int, _AyriGoruntu] = {}
        if yapistirma is not None:
            en, boy = YAPISTIRMA_BOYUTLARI[yapistirma]
            for sira, sayfa in enumerate(sayfalar):
                for nesne in sayfa.get_objects(filter=[FPDF_PAGEOBJ_IMAGE]):
                    matris = _sayfa_matrisi(nesne)
                    if abs(hypot(matris.a, matris.b) - en) < 0.5 and (
                        abs(hypot(matris.c, matris.d) - boy) < 0.5
                    ):
                        if ayri:
                            raise ValueError("Sentetik PDF'de birden çok yapıştırma görseli var.")
                        ayri[sira] = _AyriGoruntu(nesne, matris)
            if not ayri:
                raise ValueError("Yapıştırma görseli dönüştürülen PDF'de bulunamadı.")
            for sira, gorsel in ayri.items():
                sayfalar[sira].remove_obj(gorsel.nesne)
                sayfalar[sira].gen_content()
            ara = BytesIO()
            belge.save(ara)
            pdf = ara.getvalue()

        for sira, sayfa in enumerate(sayfalar):
            png = sayfa_goruntusu(pdf, sira)
            for nesne in list(sayfa.get_objects(filter=[FPDF_PAGEOBJ_IMAGE])):
                sayfa.remove_obj(nesne)
                nesne.close()
            sol, alt, sag, ust = sayfa.get_cropbox()
            with (
                Image.open(BytesIO(png)) as resim,
                closing(pdfium.PdfBitmap.from_pil(resim.convert("RGB"))) as bitmap,
            ):
                tarama = pdfium.PdfImage.new(belge)
                tarama.set_bitmap(bitmap)
                tarama.set_matrix(pdfium.PdfMatrix(sag - sol, 0, 0, ust - alt, sol, alt))
                sayfa.insert_obj(tarama)
            if sira in ayri:
                gorsel = ayri[sira]
                gorsel.nesne.set_matrix(gorsel.matris)
                sayfa.insert_obj(gorsel.nesne)
            sayfa.gen_content()

        cikti = BytesIO()
        belge.save(cikti)
        return cikti.getvalue()
