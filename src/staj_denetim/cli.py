"""EK-1 denetimi için komut satırı arayüzü."""

import argparse
import csv
from datetime import date
from pathlib import Path

from pydantic import BaseModel

from staj_denetim.alanlar import Ek1Alanlari
from staj_denetim.ayarlar import Ayarlar, GuvenlikHatasi
from staj_denetim.hat import BelgeGirdisi, etiketten_denetle, toplu_denetle
from staj_denetim.imza_kase import ImzaKaseOkumasi
from staj_denetim.model_istemcisi import OpenAIUyumluIstemci
from staj_denetim.sonuc import BelgeDenetimSonucu, Karar

_ETIKET_UZANTISI = ".etiket.json"
_CSV_SUTUNLARI = ("belge", "madde", "baslik", "karar", "karar_turu", "gerekce")


class _Etiket(BaseModel):
    alanlar: Ek1Alanlari
    imza_kase: ImzaKaseOkumasi
    beklenen: dict[int, Karar]
    yukleme_tarihi: date


def _tarih(metin: str) -> date:
    try:
        deger = date.fromisoformat(metin)
        if deger.isoformat() == metin:
            return deger
    except ValueError:
        pass
    raise ValueError(f"Tarih YYYY-AA-GG biçiminde olmalıdır ({metin!r}).")


def _belge_kimligi(ad: str) -> str:
    if ad.endswith(_ETIKET_UZANTISI):
        return ad.removesuffix(_ETIKET_UZANTISI)
    if Path(ad).suffix.lower() in (".pdf", ".docx"):
        return Path(ad).stem
    return ad


def _yukleme_tarihleri(yol: Path) -> dict[str, date]:
    tarihler = {}
    with yol.open(encoding="utf-8-sig", newline="") as dosya:
        satirlar = csv.DictReader(dosya)
        if satirlar.fieldnames != ["belge", "tarih"]:
            raise ValueError(f"{yol} dosyasının CSV başlığı belge,tarih olmalıdır.")
        for satir in satirlar:
            ad, tarih = satir["belge"], satir["tarih"]
            if None in satir or not ad or not tarih or not ad.strip():
                raise ValueError(f"{yol} dosyasında {satirlar.line_num}. satır geçersiz.")
            kimlik = _belge_kimligi(ad.strip())
            if kimlik in tarihler:
                raise ValueError(f"Yükleme tarihi birden fazla kez verilmiş ({kimlik}).")
            tarihler[kimlik] = _tarih(tarih.strip())
    return tarihler


def _girdileri_bul(yol: Path, etiket_kipi: bool) -> list[Path]:
    def uygun(girdi: Path) -> bool:
        if etiket_kipi:
            return girdi.name.endswith(_ETIKET_UZANTISI)
        return girdi.suffix.lower() == ".pdf"

    if yol.is_dir():
        uzanti = _ETIKET_UZANTISI if etiket_kipi else ".pdf"
        yollar = sorted(girdi for girdi in yol.iterdir() if uygun(girdi) and girdi.is_file())
        if yollar:
            return yollar
        raise ValueError(f"{yol} klasöründe {uzanti} dosyası bulunamadı.")
    if etiket_kipi and yol.suffix.lower() in (".docx", ".pdf"):
        yol = yol.with_suffix(_ETIKET_UZANTISI)
    if uygun(yol) and yol.is_file():
        return [yol]
    raise ValueError(f"Denetim girdisi bulunamadı veya dosya uzantısı geçersiz ({yol}).")


def _etiketleri_denetle(
    yollar: list[Path], tarihler: dict[str, date], bugun: date
) -> list[BelgeDenetimSonucu]:
    sonuclar = []
    for yol in yollar:
        kimlik = _belge_kimligi(yol.name)
        etiket = _Etiket.model_validate_json(yol.read_bytes())
        sonuclar.append(
            etiketten_denetle(
                kimlik,
                tarihler.get(kimlik, etiket.yukleme_tarihi),
                etiket.alanlar,
                etiket.imza_kase,
                etiket.beklenen,
                bugun,
            )
        )
    return sonuclar


def _modellerle_denetle(
    yollar: list[Path], tarihler: dict[str, date], bugun: date
) -> list[BelgeDenetimSonucu]:
    kimlikler = [_belge_kimligi(yol.name) for yol in yollar]
    eksik = dict.fromkeys(kimlik for kimlik in kimlikler if kimlik not in tarihler)
    if eksik:
        raise ValueError(f"Yükleme tarihi bulunamadı ({', '.join(eksik)}).")
    istemci = OpenAIUyumluIstemci(Ayarlar())
    girdiler = [
        BelgeGirdisi(yol.read_bytes(), kimlik, tarihler[kimlik])
        for yol, kimlik in zip(yollar, kimlikler, strict=True)
    ]
    return toplu_denetle(girdiler, istemci, bugun)


def _ciktilari_yaz(klasor: Path, belgeler: list[BelgeDenetimSonucu]) -> None:
    klasor.mkdir(parents=True, exist_ok=True)
    with (klasor / "sonuclar.csv").open("w", encoding="utf-8", newline="") as dosya:
        yazici = csv.writer(dosya)
        yazici.writerow(_CSV_SUTUNLARI)
        for belge in belgeler:
            kimlik = belge.belge_kimligi
            (klasor / f"{kimlik}.json").write_text(
                belge.model_dump_json(indent=2) + "\n", encoding="utf-8"
            )
            yazici.writerows(
                (kimlik, s.madde, s.baslik, s.karar, s.karar_turu, s.gerekce)
                for s in belge.sonuclar
            )
            sayimlar = belge.ozet()
            ozet = ", ".join(f"{karar}={sayimlar[karar]}" for karar in Karar)
            print(f"{kimlik}: {ozet}")


def main(argv: list[str] | None = None) -> None:
    ayristirici = argparse.ArgumentParser(prog="staj-denetim")
    alt_komutlar = ayristirici.add_subparsers(required=True)
    denetle = alt_komutlar.add_parser("denetle", help="EK-1 belgelerini denetle.")
    denetle.add_argument("girdi", type=Path, metavar="PDF_VEYA_KLASÖR")
    denetle.add_argument("--yukleme-tarihleri", type=Path, metavar="CSV")
    denetle.add_argument("--cikti", type=Path, required=True, metavar="KLASÖR")
    denetle.add_argument("--bugun", metavar="YYYY-AA-GG")
    denetle.add_argument("--alan-kaynagi", choices=("model", "etiket"), default="model")
    secenekler = ayristirici.parse_args(argv)
    etiket_kipi = secenekler.alan_kaynagi == "etiket"
    if not etiket_kipi and secenekler.yukleme_tarihleri is None:
        denetle.error("model kipinde --yukleme-tarihleri zorunludur.")

    try:
        bugun = date.today() if secenekler.bugun is None else _tarih(secenekler.bugun)
        yollar = _girdileri_bul(secenekler.girdi, etiket_kipi)
        csv_yolu = secenekler.yukleme_tarihleri
        tarihler = _yukleme_tarihleri(csv_yolu) if csv_yolu is not None else {}
        denetim = _etiketleri_denetle if etiket_kipi else _modellerle_denetle
        _ciktilari_yaz(secenekler.cikti, denetim(yollar, tarihler, bugun))
    except (OSError, ValueError, GuvenlikHatasi, csv.Error) as hata:
        denetle.error(str(hata))


if __name__ == "__main__":
    main()
