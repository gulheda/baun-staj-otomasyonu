import ctypes
import shutil
import subprocess
import sys
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from django.core.files import File
from django.db import transaction
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font

from staj_denetim.pdf_yapisi import sayfa_goruntusu

from .models import Belge, GonderimPaketi

XLSX_ICERIK_TURU = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_PDFIUM_KILIDI = Lock()
# Kötü niyetli PDF işçiyi ve ortak kilidi tutmasın (gerçek sayfa birkaç bin karakterdir).
_SAYFA_AZAMI_KARAKTER = 20_000
_METIN_AZAMI_SANIYE = 3


def pdf_sayfa_sayisi(pdf: bytes) -> int:
    with _PDFIUM_KILIDI, pdfium.PdfDocument(pdf) as belge:
        return len(belge)


def pdf_metinleri(pdf: bytes) -> tuple[list[str], list[str]]:
    """Her sayfanın metni ve son sayfadaki PDF bağlantı açıklamaları."""
    with _PDFIUM_KILIDI, pdfium.PdfDocument(pdf) as belge:
        metinler, basla = [], monotonic()
        for sayfa in belge:
            if monotonic() - basla > _METIN_AZAMI_SANIYE:
                metinler.append("")  # okunamayan sayfa olarak listelenir
                continue
            metin = sayfa.get_textpage()
            adet = min(metin.count_chars(), _SAYFA_AZAMI_KARAKTER)
            metinler.append(metin.get_text_range(0, adet) if adet else "")
        baglantilar = []
        if metinler:
            sayfa = belge[len(belge) - 1]
            konum, baglanti = ctypes.c_int(0), pdfium_c.FPDF_LINK()
            while pdfium_c.FPDFLink_Enumerate(sayfa, konum, baglanti):
                eylem = pdfium_c.FPDFLink_GetAction(baglanti)
                if boy := pdfium_c.FPDFAction_GetURIPath(belge, eylem, None, 0):
                    tampon = ctypes.create_string_buffer(boy)
                    pdfium_c.FPDFAction_GetURIPath(belge, eylem, tampon, boy)
                    baglantilar.append(tampon.value.decode(errors="replace"))
    return metinler, baglantilar


def pdf_kucuk_resim(pdf: bytes, sayfa_no: int) -> bytes:
    with _PDFIUM_KILIDI:
        with pdfium.PdfDocument(pdf) as belge:
            if not 1 <= sayfa_no <= len(belge):
                raise IndexError(sayfa_no)
            boyut = max(belge.get_page_size(sayfa_no - 1))
            dpi = min(65, int(72 * 900 / max(boyut, 1)))
            if dpi < 1:
                raise pdfium.PdfiumError("Sayfa boyutu küçük resim üretimine uygun değil.")
        return sayfa_goruntusu(pdf, sayfa=sayfa_no - 1, dpi=dpi)


def excel_dosyasi(
    sayfa_adi: str, basliklar: tuple[str, ...], satirlar: Iterable[tuple[object, ...]]
) -> bytes:
    kitap = Workbook()
    sayfa = kitap.active
    sayfa.title = sayfa_adi
    sayfa.freeze_panes = "A2"
    sayfa.append(basliklar)
    for hucre in sayfa[1]:
        hucre.font = Font(bold=True)
    for sira, satir in enumerate(satirlar, start=2):
        sayfa.append([
            ILLEGAL_CHARACTERS_RE.sub("", deger) if isinstance(deger, str) else deger
            for deger in satir
        ])
        # Formdaki metni Excel formülü veya hata değeri olarak yorumlama.
        for hucre in sayfa[sira]:
            if isinstance(hucre.value, str):
                hucre.data_type = "s"
    with BytesIO() as dosya:
        kitap.save(dosya)
        return dosya.getvalue()


@contextmanager
def belge_islemi(belge: Belge | GonderimPaketi) -> Iterator[None]:
    """Veritabanı işlemi veya depoya yazma başarısızsa yeni dosyayı da geri al."""
    try:
        with transaction.atomic():
            yield
    except Exception:
        if belge.dosya.name:
            belge.dosya.storage.delete(belge.dosya.name)
        raise


def belge_kaydet(belge: Belge, dosya: File) -> None:
    ozet = sha256()
    for parca in dosya.chunks():
        ozet.update(parca)
    dosya.seek(0)
    belge.ozgun_ad = dosya.name
    belge.boyut = dosya.size
    belge.sha256 = ozet.hexdigest()
    alan = belge.dosya.field
    depo = belge.dosya.storage
    hedef = alan.generate_filename(belge, dosya.name)
    belge.dosya.name = depo.get_available_name(hedef, max_length=alan.max_length)
    belge.dosya.name = depo.save(belge.dosya.name, dosya, max_length=alan.max_length)
    belge.basvuru.belgeler.filter(tur=belge.tur, etkin=True).update(etkin=False)
    belge.save()


_WORD = """
on run argv
    set kaynak to item 1 of argv
    set cikti to item 2 of argv
    set belgeAdi to item 3 of argv
    tell application "Microsoft Word"
        open (POSIX file kaynak)
        delay 1
        set belge to document belgeAdi
        try
            save as belge file name cikti file format format PDF
        on error mesaj
            close belge saving no
            error mesaj
        end try
        close belge saving no
    end tell
end run
"""


def pdf_donustur(docx: bytes) -> bytes | None:
    """Dönüştürücü kurulu değilse DOCX indirmeye izin ver, işlem hatalarını işçiye ilet."""
    soffice = shutil.which("soffice") or shutil.which(
        "/Applications/LibreOffice.app/Contents/MacOS/soffice"
    )
    dizin = None
    if not soffice:
        dizin = Path.home() / "Library/Containers/com.microsoft.Word/Data"
        if not (
            sys.platform == "darwin"
            and shutil.which("osascript")
            and dizin.is_dir()
            and Path("/Applications/Microsoft Word.app").is_dir()
        ):
            return None

    with TemporaryDirectory(dir=dizin) as gecici:
        kok = Path(gecici).resolve()
        kaynak = kok / f"{kok.name}.docx"
        kaynak.write_bytes(docx)
        hedef = kaynak.with_suffix(".pdf")
        if soffice:
            komut = [
                soffice,
                f"-env:UserInstallation={(kok / 'profil').as_uri()}",
                "--headless",
                "--convert-to",
                "pdf",
                "--outdir",
                str(kok),
                str(kaynak),
            ]
        else:
            komut = ["osascript", "-e", _WORD, str(kaynak), str(hedef), kaynak.name]
        subprocess.run(komut, check=True, capture_output=True, timeout=120)
        pdf = hedef.read_bytes()
        if not pdf.startswith(b"%PDF-"):
            raise ValueError("Dönüştürücü geçerli bir PDF üretmedi.")
        return pdf
