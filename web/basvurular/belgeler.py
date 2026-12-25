import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.files import File
from django.db import transaction

from .models import Belge, GonderimPaketi

XLSX_ICERIK_TURU = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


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
