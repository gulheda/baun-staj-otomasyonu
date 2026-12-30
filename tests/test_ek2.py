from io import BytesIO
from itertools import product

import pdfplumber
import pytest
from docx import Document

from staj_denetim.ek2 import (
    ek2_gerekli,
    iban_bicimle,
    iban_hatasi,
    sgk_sicil_hatasi,
    sgk_sicil_temizle,
    vergi_no_hatasi,
)
from staj_denetim.sentetik.uretici import EK2_HUCRELERI, ek2_docx_uret

# Uydurma ama kontrol hanesi tutan değerler.
IBAN = "TR240012300000000000004567"


@pytest.mark.parametrize("iban", [IBAN, "TR680001000000123456789012"])
def test_gecerli_iban(iban: str) -> None:
    assert iban_hatasi(iban) is None


@pytest.mark.parametrize(
    ("iban", "parca"),
    [
        ("TR250012300000000000004567", "kontrol"),  # kontrol hanesi bozuk
        ("TR240012300000000000004576", "kontrol"),  # iki hane yer değiştirmiş
        ("TR24001230000000000000456", "26 karakter"),  # 25 karakter
        ("DE24001230000000000000456X", "26 karakter"),
        ("", "26 karakter"),
    ],
)
def test_gecersiz_iban(iban: str, parca: str) -> None:
    assert parca in iban_hatasi(iban)


@pytest.mark.parametrize("no", ["4720012345", "1234567890", "8612345677"])
def test_gecerli_vkn(no: str) -> None:
    assert vergi_no_hatasi(no) is None


@pytest.mark.parametrize("no", ["4720012346", "0010000000", "472001234", "47200123A5", ""])
def test_gecersiz_vkn(no: str) -> None:
    assert vergi_no_hatasi(no)


def test_on_bir_haneli_vergi_no_tc_algoritmasiyla() -> None:
    assert vergi_no_hatasi("10000000146") is None
    assert vergi_no_hatasi("10000000147")


def test_sgk_sicil() -> None:
    temiz = sgk_sicil_temizle("2.6201.01.01.0123456.034.10-99.000")
    assert temiz == "26201010101234560341099000" and sgk_sicil_hatasi(temiz) is None
    assert sgk_sicil_hatasi(sgk_sicil_temizle("2 6201 01 01 0123456 034 10 99 00"))  # 25 hane
    assert sgk_sicil_hatasi("2620101010123456034109900A")


def test_gereklilik_ucretli_kamu_disi_ve_devlet_katkili() -> None:
    # K-38: yalnız ücret=E, kamu=H ve devlet katkısı=E iken; cevapsız soru "gerekmez".
    for kamu, ucret, katki in product("EH", "EH", "EH"):
        assert ek2_gerekli(kamu, ucret, katki) == ((kamu, ucret, katki) == ("H", "E", "E"))
    assert not ek2_gerekli("", "E", "E")
    assert not ek2_gerekli("H", "E", "")


def _degerler() -> dict[str, str]:
    return {anahtar: f"<{anahtar}>" for anahtar in EK2_HUCRELERI.values()} | {
        "iban": iban_bicimle(IBAN)
    }


def test_docx_sablon_basligi_ve_iban() -> None:
    belge = Document(BytesIO(ek2_docx_uret(_degerler())))
    hucreler = {h.text for t in belge.tables for r in t.rows for h in r.cells}
    assert "TR24 0012 3000 0000 0000 0045 67" in hucreler
    ust = belge.sections[0]
    for baslik in (ust.first_page_header, ust.header):
        satirlar = [r.cells[4].text for r in baslik.tables[0].rows]
        assert satirlar[0] == "KDYS.FR.0298" and "Doldurmayınız" not in satirlar
    # İmza, kaşe ve tarih kutuları şablondaki gibi boş kalır.
    assert belge.tables[1].cell(12, 3).text.startswith("Firma Kaşe İmza Tarih")
    assert belge.tables[0].cell(3, 1).text == ": <dogum_tarihi>"


def test_pdf_metin_katmani_baslik_ve_iban_tasir() -> None:
    from basvurular.belgeler import pdf_donustur

    pdf = pdf_donustur(ek2_docx_uret(_degerler()))
    if pdf is None:
        pytest.skip("PDF dönüştürücü (LibreOffice/Word) yok")
    with pdfplumber.open(BytesIO(pdf)) as belge:
        metin = "\n".join(s.extract_text() or "" for s in belge.pages)
        assert len(belge.pages) == 2
    assert "KDYS.FR.0298" in metin and "TR24 0012 3000 0000 0000 0045 67" in metin
