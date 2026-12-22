"""İki komisyon üyesinin uzlaştığı EK-1 maddelerinde sistem değerlendirmesi."""

import csv
import json
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from random import Random
from statistics import quantiles

import yaml

from staj_denetim.sonuc import Karar, KararTuru

_UYE = ("belge", "madde", "karar")
_SISTEM = ("belge", "madde", "baslik", "karar", "karar_turu", "gerekce")
_TANIMSIZ = "tanımsız"
type _Anahtar = tuple[str, int]
type _Satir = dict[str, int | float | str]


@dataclass(frozen=True)
class _Gozlem:
    belge: str
    madde: int
    baslik: str
    tur: KararTuru
    uye1: Karar
    uye2: Karar
    sistem: Karar


def _etkin_maddeler() -> list[int]:
    kaynak = files("staj_denetim").joinpath("veri", "ek1_kurallar.yaml")
    with kaynak.open(encoding="utf-8") as dosya:
        kurallar = yaml.safe_load(dosya)["kurallar"]
    return sorted(k["madde"] for k in kurallar if not k.get("kaldirildi"))


def sablon_yaz(belgeler: list[str], cikti: Path) -> None:
    """Her üye için ayrı bir boş CSV oluştur, mevcut kararları koru."""
    if not belgeler or not all(belgeler) or len(set(belgeler)) != len(belgeler):
        raise ValueError("Belge kimlikleri boş veya tekrarlı olamaz.")
    maddeler = _etkin_maddeler()
    yollar = [cikti / "uye1.csv", cikti / "uye2.csv"]
    for yol in yollar:
        if yol.exists():
            raise ValueError(f"{yol} zaten var. Şablonlar için başka bir klasör seçin.")
    cikti.mkdir(parents=True, exist_ok=True)
    for yol in yollar:
        with yol.open("x", encoding="utf-8", newline="") as dosya:
            yazici = csv.writer(dosya)
            yazici.writerow(_UYE)
            yazici.writerows((belge, m, "") for belge in belgeler for m in maddeler)


def _oku(
    yol: Path, sutunlar: tuple[str, ...], maddeler: list[int], dislanan: set[str]
) -> dict[_Anahtar, dict[str, str]]:
    kayitlar = {}
    gecerli_kararlar = (Karar.DOGRU, Karar.YANLIS) if sutunlar == _UYE else Karar
    with yol.open(encoding="utf-8-sig", newline="") as dosya:
        okuyucu = csv.DictReader(dosya, skipinitialspace=True, strict=True)
        if sorted(okuyucu.fieldnames or []) != sorted(sutunlar):
            raise ValueError(f"{yol} dosyasında beklenen sütunlar {', '.join(sutunlar)}.")
        for satir in okuyucu:
            konum = f"{yol}, satır {okuyucu.line_num}"
            if None in satir or None in satir.values() or not satir["belge"].strip():
                raise ValueError(f"{konum} geçersiz CSV kaydı.")
            belge = satir["belge"].strip()
            no = satir["madde"].strip()
            if not no.isdecimal() or int(no) not in maddeler:
                raise ValueError(f"{konum} geçersiz madde ({no}).")
            anahtar = belge, int(no)
            if anahtar in kayitlar:
                raise ValueError(f"{konum} tekrarlı belge ve madde ({belge}, {no}).")
            karar = satir["karar"].strip()
            if belge not in dislanan and karar not in gecerli_kararlar:
                raise ValueError(f"{konum} geçersiz karar ({karar}).")
            if sutunlar == _SISTEM and satir["karar_turu"].strip() not in KararTuru:
                raise ValueError(f"{konum} geçersiz karar türü.")
            kayitlar[anahtar] = {k: v.strip() for k, v in satir.items() if k != "gerekce"}
    return kayitlar


def _girdiler(uye1: Path, uye2: Path, sonuclar: Path) -> tuple[list[_Gozlem], int]:
    maddeler = _etkin_maddeler()
    sistem = _oku(sonuclar, _SISTEM, maddeler, set())
    dislanan = {b for (b, m), s in sistem.items() if m == 0 and s["karar"] == Karar.KAPSAM_DISI}
    bir = _oku(uye1, _UYE, maddeler, dislanan)
    iki = _oku(uye2, _UYE, maddeler, dislanan)
    girdiler = ((sonuclar, sistem), (uye1, bir), (uye2, iki))
    belgeler = {belge for _, kayitlar in girdiler for belge, _ in kayitlar}
    for belge in sorted(belgeler):
        for madde in maddeler:
            for yol, kayitlar in girdiler:
                if (belge, madde) not in kayitlar:
                    raise ValueError(f"{yol} dosyasında {belge} için madde {madde} eksik.")

    gozlemler = []
    bilgiler = {}
    for anahtar in sorted(sistem):
        belge, madde = anahtar
        if belge in dislanan:
            continue
        satir = sistem[anahtar]
        karar = Karar(satir["karar"])
        if karar == Karar.KAPSAM_DISI:
            raise ValueError(f"{belge} için madde 0 kapsam dışı değil, madde {madde} kapsam dışı.")
        baslik, tur = satir["baslik"], KararTuru(satir["karar_turu"])
        if not baslik or bilgiler.setdefault(madde, (baslik, tur)) != (baslik, tur):
            raise ValueError(f"Madde {madde} için başlık veya karar türü tutarsız.")
        gozlemler.append(
            _Gozlem(
                belge,
                madde,
                baslik,
                tur,
                Karar(bir[anahtar]["karar"]),
                Karar(iki[anahtar]["karar"]),
                karar,
            )
        )
    return gozlemler, len(dislanan)


def _oran(pay: int, payda: int) -> float | str:
    return pay / payda if payda else _TANIMSIZ


@dataclass(frozen=True)
class _Matris:
    """Satırlar referans, sütunlar tahmin. Pozitif sınıf YANLIS."""

    tp: int
    fn: int
    fp: int
    tn: int

    @classmethod
    def say(cls, ciftler: Iterable[tuple[Karar, Karar]]) -> "_Matris":
        sayilar = Counter(ciftler)
        p, n = Karar.YANLIS, Karar.DOGRU
        return cls(sayilar[p, p], sayilar[p, n], sayilar[n, p], sayilar[n, n])

    def kappa(self) -> tuple[float | str, str]:
        n = self.tp + self.fn + self.fp + self.tn
        if not n:
            return _TANIMSIZ, "Karşılaştırılacak çift yok."
        # Gözlenen ve rastlantısal uyumu n² ile ölçekleyerek tam sayılarla hesapla.
        gozlenen = (self.tp + self.tn) * n
        beklenen = (self.tp + self.fn) * (self.tp + self.fp) + (self.tn + self.fp) * (
            self.tn + self.fn
        )
        if beklenen == n * n:
            return _TANIMSIZ, "Tek sınıf gözlendiği için beklenen uyum 1."
        return (gozlenen - beklenen) / (n * n - beklenen), ""


def _guven_araligi(
    gozlemler: list[_Gozlem], tekrar: int, seed: int
) -> tuple[float | str, float | str]:
    """Belgeyi tüm maddeleriyle geri koyarak örnekle, havuzdaki doğruluğu hesapla."""
    toplam = Counter(g.belge for g in gozlemler)
    isabet = Counter(g.belge for g in gozlemler if g.uye1 == g.sistem)
    if not toplam:
        return _TANIMSIZ, _TANIMSIZ
    belgeler = sorted(toplam)
    rastgele = Random(seed)
    oranlar = []
    for _ in range(tekrar):
        ornek = rastgele.choices(belgeler, k=len(belgeler))
        oranlar.append(sum(isabet[b] for b in ornek) / sum(toplam[b] for b in ornek))
    if tekrar == 1:
        return oranlar[0], oranlar[0]
    sinirlar = quantiles(oranlar, n=40, method="inclusive")
    return sinirlar[0], sinirlar[-1]


def _kapsanan_olcutler(gozlemler: list[_Gozlem], tekrar: int, seed: int) -> _Satir:
    m = _Matris.say((g.uye1, g.sistem) for g in gozlemler)
    kappa, neden = m.kappa()
    alt, ust = _guven_araligi(gozlemler, tekrar, seed)
    return {
        "tp": m.tp,
        "fn": m.fn,
        "fp": m.fp,
        "tn": m.tn,
        "dogruluk": _oran(m.tp + m.tn, len(gozlemler)),
        "ga95_alt": alt,
        "ga95_ust": ust,
        "precision": _oran(m.tp, m.tp + m.fp),
        "recall": _oran(m.tp, m.tp + m.fn),
        "f1": _oran(2 * m.tp, 2 * m.tp + m.fp + m.fn),
        "kapsanan_kappa": kappa,
        "kapsanan_kappa_nedeni": neden,
    }


def _olcutler(gozlemler: list[_Gozlem], tekrar: int, seed: int) -> _Satir:
    uyeler = _Matris.say((g.uye1, g.uye2) for g in gozlemler)
    kappa, neden = uyeler.kappa()
    uzlasilan = [g for g in gozlemler if g.uye1 == g.uye2]
    kararli = [g for g in uzlasilan if g.sistem != Karar.BELIRSIZ]
    kesin = _kapsanan_olcutler(kararli, tekrar, seed)
    alt, ust = kesin["ga95_alt"], kesin["ga95_ust"]
    if len(kararli) != len(uzlasilan):
        alt, ust = _guven_araligi(uzlasilan, tekrar, seed)
    return {
        "uye_n": len(gozlemler),
        "uye_uyum_yuzdesi": _oran(100 * len(uzlasilan), len(gozlemler)),
        "uye_kappa": kappa,
        "uye_kappa_nedeni": neden,
        "uzlasilmayan": len(gozlemler) - len(uzlasilan),
        "n": len(uzlasilan),
        "kararli_n": len(kararli),
        "belirsiz": len(uzlasilan) - len(kararli),
        "kapsama": _oran(len(kararli), len(uzlasilan)),
        **kesin,
        "kati_dogruluk": _oran(sum(g.uye1 == g.sistem for g in uzlasilan), len(uzlasilan)),
        "kati_ga95_alt": alt,
        "kati_ga95_ust": ust,
    }


def _metin(deger: int | float | str) -> str:
    return f"{deger:.3f}" if isinstance(deger, float) else str(deger)


def _tex(metin: str) -> str:
    ozel = {"\\": r"\textbackslash{}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}
    return "".join(ozel.get(c, "\\" + c if c in "#$%&_{}" else c) for c in metin)


def _tablolari_yaz(cikti: Path, satirlar: list[_Satir], tekrar: int, seed: int) -> None:
    notlar = (
        "Pozitif sınıf YANLIS. Doğruluk için %95 güven aralıkları belge düzeyinde "
        f"bootstrap ile hesaplandı ({tekrar} tekrar, tohum {seed}). "
        "Kapsanan kararlarda sistem DOGRU veya YANLIS yanıtı verdi. "
        "Katı doğruluk hesabında BELIRSIZ hata sayıldı. "
        "Kappa tek sınıfta veya karşılaştırılabilir çift yoksa tanımsızdır. "
        "Paydası sıfır olan oranlar da tanımsızdır."
    )
    md = [notlar, ""]
    tex = [
        r"% Önsöze \usepackage{longtable} ekleyin.",
        r"\begingroup",
        r"\scriptsize",
        r"\setlength{\tabcolsep}{2pt}",
        _tex(notlar) + r"\par",
    ]
    for onek, baslik in (
        ("", "Sistem ve komisyon uzlaşısı (kapsanan kararlar)"),
        ("kati_", "Sistem ve komisyon uzlaşısı (katı değerlendirme, BELIRSIZ hata sayılır)"),
        ("uye_", "İki komisyon üyesinin uzlaşma filtresi öncesindeki uyumu"),
    ):
        sutunlar = ["Madde", "Başlık", "n"]
        if onek == "uye_":
            sutunlar += ["Uyum (%)", "Kappa"]
        elif onek == "kati_":
            sutunlar += ["Doğruluk [%95 GA]", "Kapsama"]
        else:
            sutunlar += ["Doğruluk [%95 GA]", "F1", "Kappa (kapsanan)"]
        md.extend(
            [
                f"## {baslik}",
                "",
                "| " + " | ".join(sutunlar) + " |",
                "| " + " | ".join(["---"] * len(sutunlar)) + " |",
            ]
        )
        bicim = "rp{0.38\\linewidth}" + "r" * (len(sutunlar) - 2)
        tex.extend(
            [
                rf"\begin{{longtable}}{{{bicim}}}",
                rf"\caption{{{_tex(baslik)}}}\\",
                " & ".join(map(_tex, sutunlar)) + r" \\ \hline",
                r"\endhead",
            ]
        )
        for s in satirlar:
            degerler = [str(s.get("madde", "")), " ".join(str(s["baslik"]).split())]
            if onek == "uye_":
                degerler.extend(
                    [str(s["uye_n"]), _metin(s["uye_uyum_yuzdesi"]), _metin(s["uye_kappa"])]
                )
            else:
                n = s["n"] if onek else s["kararli_n"]
                dogruluk = _metin(s[onek + "dogruluk"])
                if n:
                    alt, ust = _metin(s[onek + "ga95_alt"]), _metin(s[onek + "ga95_ust"])
                    dogruluk += f" [{alt}, {ust}]"
                degerler.extend([str(n), dogruluk])
                if onek == "kati_":
                    degerler.append(_metin(s["kapsama"]))
                else:
                    degerler.extend([_metin(s["f1"]), _metin(s["kapsanan_kappa"])])
            md.append("| " + " | ".join(d.replace("|", r"\|") for d in degerler) + " |")
            tex.append(" & ".join(map(_tex, degerler)) + r" \\")
        md.append("")
        tex.append(r"\end{longtable}")
    tex.append(r"\endgroup")
    (cikti / "tablolar.md").write_text("\n".join(md), encoding="utf-8")
    (cikti / "tablolar.tex").write_text("\n".join(tex) + "\n", encoding="utf-8")


def _csv_yaz(yol: Path, satirlar: list[_Satir], sutunlar: list[str]) -> None:
    with yol.open("w", encoding="utf-8", newline="") as dosya:
        yazici = csv.DictWriter(dosya, fieldnames=sutunlar)
        yazici.writeheader()
        yazici.writerows(satirlar)


def degerlendir(
    uye1: Path, uye2: Path, sonuclar: Path, cikti: Path, *, tekrar: int = 2000, seed: int = 42
) -> _Satir:
    """Raporları yaz ve genel ölçütleri döndür. kati_ önekli alanlar BELIRSIZ'i hata sayar."""
    if tekrar < 1:
        raise ValueError("Bootstrap tekrar sayısı pozitif olmalıdır.")
    gozlemler, dislanan = _girdiler(uye1, uye2, sonuclar)
    for ad in ("madde_bazinda.csv", "tur_bazinda.csv", "genel.json", "tablolar.md", "tablolar.tex"):
        yol = cikti / ad
        if yol.exists() and any(yol.samefile(girdi) for girdi in (uye1, uye2, sonuclar)):
            raise ValueError(f"{yol} çıktısı bir girdi dosyasıyla çakışıyor.")
    maddeler: dict[int, list[_Gozlem]] = defaultdict(list)
    turler: dict[KararTuru, list[_Gozlem]] = defaultdict(list)
    for g in gozlemler:
        maddeler[g.madde].append(g)
        turler[g.tur].append(g)

    genel = _olcutler(gozlemler, tekrar, seed)
    madde_satirlari = [
        {
            "madde": m,
            "baslik": grup[0].baslik,
            "karar_turu": grup[0].tur,
            **_olcutler(grup, tekrar, seed),
        }
        for m, grup in sorted(maddeler.items())
    ]
    tur_satirlari = [
        {"karar_turu": tur, **_olcutler(turler[tur], tekrar, seed)} for tur in KararTuru
    ]
    ozet = {
        "belge_sayisi": len({g.belge for g in gozlemler}),
        "kapsam_disi": dislanan,
        "bootstrap_tekrar": tekrar,
        "seed": seed,
        **genel,
    }
    cikti.mkdir(parents=True, exist_ok=True)
    _csv_yaz(
        cikti / "madde_bazinda.csv", madde_satirlari, ["madde", "baslik", "karar_turu", *genel]
    )
    _csv_yaz(cikti / "tur_bazinda.csv", tur_satirlari, ["karar_turu", *genel])
    (cikti / "genel.json").write_text(
        json.dumps(ozet, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    satirlar = madde_satirlari + [{"baslik": s["karar_turu"], **s} for s in tur_satirlari]
    _tablolari_yaz(cikti, [*satirlar, {"baslik": "Genel", **genel}], tekrar, seed)
    return ozet
