"""Sentetik pilotta model ve etiket kiplerinin kararlarını karşılaştırır."""

import csv
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from statistics import mean

from staj_denetim.ayarlar import sentetik_yollari_dogrula
from staj_denetim.sonuc import Karar

VARSAYILAN_GUVENILIR_ESIK = 0.95
VARSAYILAN_DIKKAT_ESIK = 0.80
_GIRDI_SUTUNLARI = {"belge", "madde", "karar", "gerekce"}
_CIKTI_SUTUNLARI = (
    "madde",
    "n",
    "uyum_orani",
    "belirsiz_orani",
    "sinif",
    "uyusmazliklar",
)


@dataclass(frozen=True)
class _KararKaydi:
    karar: Karar
    gerekce: str


@dataclass(frozen=True)
class _MaddeOlcumu:
    madde: int
    n: int
    uyum: float
    belirsiz_orani: float
    sinif: str
    uyusmazliklar: list[dict[str, str | int]]


def _kararlari_oku(yol: Path) -> dict[tuple[str, int], _KararKaydi]:
    kayitlar = {}
    with yol.open(encoding="utf-8-sig", newline="") as dosya:
        okuyucu = csv.DictReader(dosya, strict=True)
        sutunlar = okuyucu.fieldnames or []
        if not _GIRDI_SUTUNLARI.issubset(sutunlar) or len(set(sutunlar)) != len(sutunlar):
            raise ValueError(f"{yol} dosyasında belge, madde, karar ve gerekce sütunları gerekir.")
        for satir in okuyucu:
            konum = f"{yol}, satır {okuyucu.line_num}"
            if None in satir or None in satir.values():
                raise ValueError(f"{konum} geçersiz CSV kaydı.")
            belge, madde, karar = satir["belge"], satir["madde"].strip(), satir["karar"].strip()
            if not belge.strip() or Path(belge).name != belge or belge in {".", ".."}:
                raise ValueError(f"{konum} geçersiz belge kimliği.")
            if not madde.isdecimal() or not 0 <= int(madde) <= 26:
                raise ValueError(f"{konum} geçersiz madde ({madde}).")
            if karar not in Karar:
                raise ValueError(f"{konum} geçersiz karar ({karar}).")
            anahtar = belge, int(madde)
            if anahtar in kayitlar:
                raise ValueError(f"{konum} tekrarlı belge ve madde ({belge}, {madde}).")
            kayitlar[anahtar] = _KararKaydi(Karar(karar), satir["gerekce"])
    return kayitlar


def _model_sureleri(klasor: Path, belgeler: set[str]) -> list[float]:
    sureler = []
    for belge in sorted(belgeler):
        yol = klasor / f"{belge}.json"
        sentetik_yollari_dogrula(yol)
        try:
            kayit = json.loads(yol.read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        iz = kayit.get("iz") if isinstance(kayit, dict) else None
        sure = iz.get("sure_saniye") if isinstance(iz, dict) else None
        if sure is None:
            continue
        if type(sure) not in (int, float) or not isfinite(sure) or sure < 0:
            raise ValueError(f"{yol} dosyasında iz.sure_saniye geçersiz.")
        sureler.append(sure)
    return sureler


def _sinif(uyum: float, guvenilir_esik: float, dikkat_esik: float) -> str:
    if uyum >= guvenilir_esik:
        return "güvenilir"
    if uyum >= dikkat_esik:
        return "dikkat"
    return "güvenilmez"


def pilot_karsilastir(
    model: Path,
    etiket: Path,
    cikti: Path,
    *,
    guvenilir_esik: float = VARSAYILAN_GUVENILIR_ESIK,
    dikkat_esik: float = VARSAYILAN_DIKKAT_ESIK,
) -> None:
    """Eşleşen CSV çiftlerinden madde ölçümlerini ve kısa özeti yazar."""
    if not 0 <= dikkat_esik <= guvenilir_esik <= 1:
        raise ValueError("Eşikler 0 ≤ dikkat ≤ güvenilir ≤ 1 koşulunu sağlamalıdır.")

    model_csv = model / "sonuclar.csv"
    etiket_csv = etiket / "sonuclar.csv"
    madde_csv = cikti / "pilot_madde.csv"
    ozet_md = cikti / "pilot_ozet.md"
    sentetik_yollari_dogrula(model_csv, etiket_csv, madde_csv, ozet_md)
    model_kararlari = _kararlari_oku(model_csv)
    etiket_kararlari = _kararlari_oku(etiket_csv)
    for kip, eksik in (
        ("Model", etiket_kararlari.keys() - model_kararlari.keys()),
        ("Etiket", model_kararlari.keys() - etiket_kararlari.keys()),
    ):
        if eksik:
            belge, madde = min(eksik)
            raise ValueError(f"{kip} çıktısında {belge} için madde {madde} eksik.")
    if not model_kararlari:
        raise ValueError("Karşılaştırılacak belge ve madde çifti yok.")

    madde_belgeleri = defaultdict(list)
    for belge, madde in sorted(model_kararlari):
        madde_belgeleri[madde].append(belge)

    satirlar = []
    for madde, belgeler in sorted(madde_belgeleri.items()):
        belirsiz = 0
        uyusmazliklar: list[dict[str, str | int]] = []
        for belge in belgeler:
            model_kaydi = model_kararlari[belge, madde]
            etiket_kaydi = etiket_kararlari[belge, madde]
            belirsiz += model_kaydi.karar == Karar.BELIRSIZ
            if model_kaydi.karar != etiket_kaydi.karar:
                uyusmazliklar.append(
                    {
                        "belge": belge,
                        "madde": madde,
                        "model_karar": model_kaydi.karar,
                        "etiket_karar": etiket_kaydi.karar,
                        "model_gerekce": model_kaydi.gerekce,
                        "etiket_gerekce": etiket_kaydi.gerekce,
                    }
                )
        n = len(belgeler)
        uyum = (n - len(uyusmazliklar)) / n
        satirlar.append(
            _MaddeOlcumu(
                madde,
                n,
                uyum,
                belirsiz / n,
                _sinif(uyum, guvenilir_esik, dikkat_esik),
                uyusmazliklar,
            )
        )

    belgeler = {belge for belge, _ in model_kararlari}
    sureler = _model_sureleri(model, belgeler)
    ortalama = f"{mean(sureler):.2f} saniye" if sureler else "ölçüm yok"
    sinif_sayilari = Counter(satir.sinif for satir in satirlar)
    dagilim = ", ".join(
        f"{sinif_sayilari[sinif]} {sinif}" for sinif in ("güvenilir", "dikkat", "güvenilmez")
    )
    ozet = [
        "# Sentetik pilot özeti",
        "",
        f"- Belge sayısı {len(belgeler)}",
        f"- Ortalama model denetim süresi {ortalama} ({len(sureler)}/{len(belgeler)} belge)",
        f"- Uyum eşikleri ≥ {guvenilir_esik:.2%} güvenilir, ≥ {dikkat_esik:.2%} dikkat, "
        "altı güvenilmez",
        f"- Madde sınıfları {dagilim}",
        "",
        "## Uyumu en düşük 5 madde",
        "",
        "| Madde | Çift sayısı | Uyum | Model BELIRSIZ | Sınıf |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for satir in sorted(satirlar, key=lambda s: (s.uyum, s.madde))[:5]:
        ozet.append(
            f"| {satir.madde} | {satir.n} | {satir.uyum:.2%} | {satir.belirsiz_orani:.2%} "
            f"| {satir.sinif} |"
        )
    ozet.extend(["", "Uyuşmayan kararlar ve gerekçeleri `pilot_madde.csv` dosyasındadır."])

    cikti.mkdir(parents=True, exist_ok=True)
    with madde_csv.open("w", encoding="utf-8", newline="") as dosya:
        yazici = csv.writer(dosya)
        yazici.writerow(_CIKTI_SUTUNLARI)
        for satir in satirlar:
            yazici.writerow(
                (
                    satir.madde,
                    satir.n,
                    satir.uyum,
                    satir.belirsiz_orani,
                    satir.sinif,
                    json.dumps(satir.uyusmazliklar, ensure_ascii=False),
                )
            )
    ozet_md.write_text("\n".join(ozet) + "\n", encoding="utf-8")
