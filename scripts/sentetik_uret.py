#!/usr/bin/env python3
"""Sentetik EK-1 geliştirme kümesini üretir."""

import argparse
import json
from pathlib import Path

from staj_denetim.imza_kase import ImzaKaseOkumasi
from staj_denetim.sentetik import uret
from staj_denetim.sentetik.gorseller import Yapistirma, pdf_sayfasina_uygula

_CIKTI = Path(__file__).resolve().parents[1] / "veri" / "sentetik" / "uretilen"


def _pdfleri_isle(gecici_dizin: Path, belge_adi: str | None = None) -> None:
    belgeler = (
        [_CIKTI / Path(belge_adi).name] if belge_adi is not None else sorted(_CIKTI.glob("*.docx"))
    )
    for belge in belgeler:
        etiket = json.loads(belge.with_suffix(".etiket.json").read_text(encoding="utf-8"))
        okuma = ImzaKaseOkumasi.model_validate(etiket["imza_kase"])
        yapistirma: Yapistirma | None = None
        if okuma.yetkili_kase.yapistirilmis_gorunum:
            yapistirma = "kase"
        if okuma.ogrenci_imza.yapistirilmis_gorunum:
            yapistirma = "imza"
        pdf = belge.with_suffix(".pdf")
        kaynak = (gecici_dizin / pdf.name).read_bytes()
        pdf.write_bytes(pdf_sayfasina_uygula(kaynak, yapistirma))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adet", type=int, default=40)
    parser.add_argument("--tohum", type=int, default=42)
    parser.add_argument("--pdf-dizini", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--pdf-belge", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.pdf_dizini is not None:
        _pdfleri_isle(args.pdf_dizini, args.pdf_belge)
        return
    if args.adet < 0:
        parser.error("--adet negatif olamaz.")
    belgeler = uret(args.adet, args.tohum, _CIKTI)
    print(f"{len(belgeler)} etiketli DOCX üretildi. Çıktı klasörü {_CIKTI}")


if __name__ == "__main__":
    main()
