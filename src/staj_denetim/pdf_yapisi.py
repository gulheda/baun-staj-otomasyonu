"""EK-1 sayfalarının metin etiketleri ve PDF'e gömülü görüntüleri."""

from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from math import hypot
from typing import Literal

import pdfplumber
import pypdfium2 as pdfium
from pdfplumber.page import Page
from PIL import Image
from pypdfium2.raw import FPDF_PAGEOBJ_IMAGE

type BBox = tuple[float, float, float, float]  # sol, üst, sağ, alt (sol üst köşeye göre)
type Kutu = Literal["yetkili", "ogrenci"]

_ETIKETLER = {"yetkili": "İmza/Kaşe", "ogrenci": "Öğrencinin Onayı"}
_DESENLER = {
    "İmza/Kaşe": r"(?i)imza\s*/\s*ka[şs]e",
    "Öğrencinin Onayı": r"(?i)[öo][ğg]rencinin\s+onayı",
}


@dataclass(frozen=True)
class GomuluGoruntu:
    bbox: BBox
    piksel_boyutu: tuple[int, int]
    etkin_dpi: tuple[float, float]
    sha256: str
    dhash: int

    @property
    def tam_sayfa(self) -> bool:
        sol, ust, sag, alt = self.bbox
        return (sag - sol) * (alt - ust) >= 0.9


@dataclass(frozen=True)
class SayfaIncelemesi:
    metin_katmani_var: bool
    gomulu_goruntuler: list[GomuluGoruntu]
    etiket_konumlari: dict[str, BBox]

    @property
    def tarama_mi(self) -> bool:
        return sum(g.tam_sayfa for g in self.gomulu_goruntuler) == 1


@dataclass(frozen=True)
class PdfIncelemesi:
    sayfalar: list[SayfaIncelemesi]


def sayfa_goruntusu(pdf: bytes, sayfa: int = 0, dpi: int = 200) -> bytes:
    """Sıfırdan başlayan sayfa numarasını kullanarak PNG üretir."""
    with pdfium.PdfDocument(pdf) as belge, closing(belge[sayfa]) as sayfa_nesnesi:
        with closing(sayfa_nesnesi.render(scale=dpi / 72)) as bitmap:
            cikti = BytesIO()
            bitmap.to_pil().save(cikti, format="PNG", dpi=(dpi, dpi))
            return cikti.getvalue()


def _dhash(resim: Image.Image) -> int:
    gri = resim.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    ozet = 0
    for y in range(8):
        for x in range(8):
            ozet = (ozet << 1) | (gri.getpixel((x, y)) > gri.getpixel((x + 1, y)))
    return ozet


def _sinirla(deger: float) -> float:
    return min(1.0, max(0.0, deger))


def _goruntu_incele(resim: pdfium.PdfImage, sayfa: pdfium.PdfPage) -> GomuluGoruntu:
    # Görüntünün birim karesini, varsa iç içe Form XObject dönüşümleriyle sayfaya taşı.
    matris = resim.get_matrix()
    form = resim.container
    while form is not None:
        matris = matris.multiply(form.get_matrix())
        form = form.container

    donus = pdfium.PdfMatrix().rotate(sayfa.get_rotation())
    x0, y0, x1, y1 = donus.on_rect(*sayfa.get_mediabox())
    sol, alt, sag, ust = matris.multiply(donus).on_rect(0, 0, 1, 1)
    bbox = (
        _sinirla((sol - x0) / (x1 - x0)),
        _sinirla((y1 - ust) / (y1 - y0)),
        _sinirla((sag - x0) / (x1 - x0)),
        _sinirla((y1 - alt) / (y1 - y0)),
    )
    genislik, yukseklik = resim.get_px_size()
    en = hypot(matris.a, matris.b)
    boy = hypot(matris.c, matris.d)
    dpi = (72 * genislik / en if en else 0.0, 72 * yukseklik / boy if boy else 0.0)
    bitmap = resim.get_bitmap()
    with bitmap.to_pil() as pikseller:
        ozet = _dhash(pikseller)
    sha = sha256(resim.get_data()).hexdigest()
    return GomuluGoruntu(bbox, (genislik, yukseklik), dpi, sha, ozet)


def _etiketler(sayfa: Page) -> dict[str, BBox]:
    konumlar = {}
    x0, y0, _, _ = sayfa.bbox
    for ad, desen in _DESENLER.items():
        if eslesmeler := sayfa.search(desen, return_chars=False):
            etiket = eslesmeler[0]
            konumlar[ad] = (
                _sinirla((etiket["x0"] - x0) / sayfa.width),
                _sinirla((etiket["top"] - y0) / sayfa.height),
                _sinirla((etiket["x1"] - x0) / sayfa.width),
                _sinirla((etiket["bottom"] - y0) / sayfa.height),
            )
    return konumlar


def pdf_incele(pdf: bytes) -> PdfIncelemesi:
    sayfalar = []
    with pdfplumber.open(BytesIO(pdf)) as metin, pdfium.PdfDocument(pdf) as belge:
        for sira, sayfa in enumerate(metin.pages):
            with closing(belge[sira]) as katman:
                goruntuler = [
                    _goruntu_incele(resim, katman)
                    for resim in katman.get_objects(filter=[FPDF_PAGEOBJ_IMAGE])
                ]
            sayfalar.append(SayfaIncelemesi(bool(sayfa.chars), goruntuler, _etiketler(sayfa)))
    return PdfIncelemesi(sayfalar)


def kutudaki_yapistirma(incelem: PdfIncelemesi, kutu: Kutu) -> bool | None:
    """Etiketin genişliğinde, altında sayfa yüksekliğinin %15'ine kadar arar."""
    konum_bulundu = False
    for sayfa in incelem.sayfalar:
        etiket = sayfa.etiket_konumlari.get(_ETIKETLER[kutu])
        if etiket is None:
            continue
        konum_bulundu = True
        sol, ust, sag, alt = etiket
        sinir = alt + 0.15
        for x0, y0, x1, _ in sayfa.etiket_konumlari.values():
            if y0 >= alt and x0 < sag and x1 > sol:
                sinir = min(sinir, y0)
        for goruntu in sayfa.gomulu_goruntuler:
            if goruntu.tam_sayfa:
                continue
            x0, y0, x1, y1 = goruntu.bbox
            if max(x0, sol) < min(x1, sag) and max(y0, ust) < min(y1, sinir):
                return True
    if konum_bulundu:
        return False
    return None
