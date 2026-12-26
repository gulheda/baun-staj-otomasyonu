"""EK-1 denetimi için komut satırı arayüzü."""

import argparse
import csv
import json
from datetime import date
from pathlib import Path

from pydantic import BaseModel

from staj_denetim.alanlar import Ek1Alanlari
from staj_denetim.ayarlar import Ayarlar, GuvenlikHatasi, sentetik_yollari_dogrula
from staj_denetim.degerlendirme import degerlendir, sablon_yaz
from staj_denetim.hat import BelgeGirdisi, etiketten_denetle, toplu_denetle
from staj_denetim.imza_kase import ImzaKaseOkumasi
from staj_denetim.model_istemcisi import OpenAIUyumluIstemci
from staj_denetim.pilot_olcum import (
    VARSAYILAN_DIKKAT_ESIK,
    VARSAYILAN_GUVENILIR_ESIK,
    pilot_karsilastir,
)
from staj_denetim.sonuc import BelgeDenetimSonucu, Karar

_ETIKET_UZANTISI = ".etiket.json"
_SONUC_CSV_ADI = "sonuclar.csv"
_CSV_SUTUNLARI = ("belge", "madde", "baslik", "karar", "karar_turu", "gerekce")


class _Etiket(BaseModel):
    alanlar: Ek1Alanlari
    imza_kase: ImzaKaseOkumasi
    beklenen: dict[int, Karar]
    yukleme_tarihi: date
    donem_staji: bool = False
    staj_gunleri: tuple[int, ...] | None = None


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


def _cikti_cakismasini_dogrula(csv_yolu: Path, klasor: Path, girdiler: list[Path]) -> None:
    tarih_dosyasi = csv_yolu.resolve()
    cikti_adlari = [_SONUC_CSV_ADI, *(f"{_belge_kimligi(yol.name)}.json" for yol in girdiler)]
    for ad in cikti_adlari:
        cikti_yolu = klasor / ad
        if cikti_yolu.resolve() == tarih_dosyasi:
            raise ValueError(
                f"Yükleme tarihleri dosyası çıktı dosyasıyla çakışıyor ({cikti_yolu})."
            )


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
                etiket.donem_staji,
                etiket.staj_gunleri,
            )
        )
    return sonuclar


def _donem_staji(yol: Path, kimlik: str) -> tuple[bool, tuple[int, ...] | None]:
    """Sentetik belgenin yanındaki etiketten staj türü ve günleri; etiket yoksa yaz stajı."""
    etiket = yol.with_name(f"{kimlik}{_ETIKET_UZANTISI}")
    if not etiket.is_file():
        return False, None
    veri = json.loads(etiket.read_bytes())
    gunler = veri.get("staj_gunleri")
    return veri.get("donem_staji", False) is True, tuple(gunler) if gunler is not None else None


def _modellerle_denetle(
    yollar: list[Path], tarihler: dict[str, date], bugun: date
) -> list[BelgeDenetimSonucu]:
    kimlikler = [_belge_kimligi(yol.name) for yol in yollar]
    eksik = dict.fromkeys(kimlik for kimlik in kimlikler if kimlik not in tarihler)
    if eksik:
        raise ValueError(f"Yükleme tarihi bulunamadı ({', '.join(eksik)}).")
    istemci = OpenAIUyumluIstemci(Ayarlar())
    girdiler = [
        BelgeGirdisi(yol.read_bytes(), kimlik, tarihler[kimlik], *_donem_staji(yol, kimlik))
        for yol, kimlik in zip(yollar, kimlikler, strict=True)
    ]
    return toplu_denetle(girdiler, istemci, bugun)


def _ciktilari_yaz(klasor: Path, belgeler: list[BelgeDenetimSonucu]) -> None:
    klasor.mkdir(parents=True, exist_ok=True)
    with (klasor / _SONUC_CSV_ADI).open("w", encoding="utf-8", newline="") as dosya:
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
    alt_komutlar = ayristirici.add_subparsers(dest="komut", required=True)
    denetle = alt_komutlar.add_parser("denetle", help="EK-1 belgelerini denetle.")
    denetle.add_argument("girdi", type=Path, metavar="PDF_VEYA_KLASÖR")
    denetle.add_argument("--yukleme-tarihleri", type=Path, metavar="CSV")
    denetle.add_argument("--cikti", type=Path, required=True, metavar="KLASÖR")
    denetle.add_argument("--bugun", metavar="YYYY-AA-GG")
    denetle.add_argument("--alan-kaynagi", choices=("model", "etiket"), default="model")
    sablon = alt_komutlar.add_parser("sablon", help="Boş uye1.csv ve uye2.csv dosyalarını üret.")
    belge_secenekleri = sablon.add_mutually_exclusive_group(required=True)
    belge_secenekleri.add_argument(
        "--belgeler",
        nargs="+",
        metavar="KİMLİK",
        help="Boşluk veya virgülle ayrılmış belge kimlikleri.",
    )
    belge_secenekleri.add_argument(
        "--belge",
        action="append",
        metavar="KİMLİK",
        help="Tek belge kimliği veya dosya adı. Her belge için bir kez kullanılır.",
    )
    sablon.add_argument("--cikti", type=Path, default=Path("."), metavar="KLASÖR")
    analiz = alt_komutlar.add_parser(
        "degerlendir", help="Sistemi komisyon uzlaşısıyla karşılaştır."
    )
    for ad in ("uye1", "uye2", "sonuclar"):
        analiz.add_argument(f"--{ad}", type=Path, required=True, metavar="CSV")
    analiz.add_argument("--cikti", type=Path, required=True, metavar="KLASÖR")
    analiz.add_argument("--bootstrap", type=int, default=2000, help="Tekrar sayısı (2000).")
    analiz.add_argument("--seed", type=int, default=42, help="Bootstrap tohumu (42).")
    pilot = alt_komutlar.add_parser(
        "pilot-karsilastir", help="Sentetik pilotta model ve etiket kararlarını karşılaştır."
    )
    for ad in ("model", "etiket", "cikti"):
        pilot.add_argument(f"--{ad}", type=Path, required=True, metavar="KLASÖR")
    pilot.add_argument(
        "--guvenilir-esik",
        type=float,
        default=VARSAYILAN_GUVENILIR_ESIK,
        help="Güvenilir sınıfı için asgari uyum (0.95).",
    )
    pilot.add_argument(
        "--dikkat-esik",
        type=float,
        default=VARSAYILAN_DIKKAT_ESIK,
        help="Dikkat sınıfı için asgari uyum (0.80).",
    )
    secenekler = ayristirici.parse_args(argv)
    if secenekler.komut == "pilot-karsilastir":
        try:
            pilot_karsilastir(
                secenekler.model,
                secenekler.etiket,
                secenekler.cikti,
                guvenilir_esik=secenekler.guvenilir_esik,
                dikkat_esik=secenekler.dikkat_esik,
            )
            print(f"Pilot ölçümleri {secenekler.cikti} klasörüne yazıldı.")
        except (OSError, ValueError, GuvenlikHatasi, csv.Error) as hata:
            pilot.error(str(hata))
        return
    if secenekler.komut == "sablon":
        try:
            adlar = secenekler.belge
            if adlar is None:
                adlar = [ad.strip() for grup in secenekler.belgeler for ad in grup.split(",")]
            belgeler = [_belge_kimligi(ad) for ad in adlar]
            sablon_yaz(belgeler, secenekler.cikti)
            print(f"{len(belgeler)} belge için uye1.csv ve uye2.csv oluşturuldu.")
        except (OSError, ValueError, csv.Error) as hata:
            sablon.error(str(hata))
        return
    if secenekler.komut == "degerlendir":
        try:
            yollar = secenekler.uye1, secenekler.uye2, secenekler.sonuclar
            sentetik_yollari_dogrula(*yollar)
            ozet = degerlendir(
                *yollar, secenekler.cikti, tekrar=secenekler.bootstrap, seed=secenekler.seed
            )
            print(
                f"Belge={ozet['belge_sayisi']}, kapsam dışı={ozet['kapsam_disi']}, "
                f"uzlaşılan={ozet['n']}, uzlaşılmayan={ozet['uzlasilmayan']}, "
                f"kapsama={ozet['kapsama']}, doğruluk={ozet['dogruluk']}, "
                f"katı doğruluk={ozet['kati_dogruluk']}"
            )
        except (OSError, ValueError, GuvenlikHatasi, csv.Error) as hata:
            analiz.error(str(hata))
        return

    etiket_kipi = secenekler.alan_kaynagi == "etiket"
    if not etiket_kipi and secenekler.yukleme_tarihleri is None:
        denetle.error("model kipinde --yukleme-tarihleri zorunludur.")

    try:
        bugun = date.today() if secenekler.bugun is None else _tarih(secenekler.bugun)
        csv_yolu = secenekler.yukleme_tarihleri
        sentetik_yollari_dogrula(secenekler.girdi, csv_yolu)
        yollar = _girdileri_bul(secenekler.girdi, etiket_kipi)
        sentetik_yollari_dogrula(*yollar)
        tarihler = {}
        if csv_yolu is not None:
            _cikti_cakismasini_dogrula(csv_yolu, secenekler.cikti, yollar)
            tarihler = _yukleme_tarihleri(csv_yolu)
        denetim = _etiketleri_denetle if etiket_kipi else _modellerle_denetle
        _ciktilari_yaz(secenekler.cikti, denetim(yollar, tarihler, bugun))
    except (OSError, ValueError, GuvenlikHatasi, csv.Error) as hata:
        denetle.error(str(hata))


if __name__ == "__main__":
    main()
