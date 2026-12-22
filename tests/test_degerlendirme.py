import csv
import json
from pathlib import Path

import pytest

from staj_denetim import cli
from staj_denetim.degerlendirme import degerlendir

type Girdiler = tuple[Path, Path, Path]


def _csv(yol: Path) -> list[dict[str, str]]:
    with yol.open(encoding="utf-8", newline="") as dosya:
        return list(csv.DictReader(dosya))


@pytest.fixture
def girdiler(tmp_path: Path) -> Girdiler:
    # Her üçlü sırasıyla üye 1, üye 2 ve sistem. Yalnız C/1'de anlaşmazlık var.
    kararlar = {"D": "DOGRU", "Y": "YANLIS", "B": "BELIRSIZ"}
    ornek = [
        (0, "Belge", "MODEL", ("DDD", "DDD", "DDD")),
        (1, "Numara", "KURAL", ("YYY", "DDY", "YDD")),
        (2, "Ad & soyad", "KURAL", ("DDD", "YYD", "YYY")),
        (19, "Kaşe_1 | %", "MODEL_PDF", ("YYB", "DDD", "YYD")),
    ]
    bir, iki, sistem = (tmp_path / ad for ad in ("uye1.csv", "uye2.csv", "sonuclar.csv"))
    uyeler: list[list[str]] = [[], []]
    with sistem.open("w", encoding="utf-8", newline="") as dosya:
        yazici = csv.writer(dosya)
        yazici.writerow(["belge", "madde", "baslik", "karar", "karar_turu", "gerekce"])
        for madde, baslik, tur, ucluler in ornek:
            for belge, uclu in zip("ABC", ucluler, strict=True):
                for i in (0, 1):
                    uyeler[i].append(f"{belge},{madde},{kararlar[uclu[i]]}\n")
                yazici.writerow([belge, madde, baslik, kararlar[uclu[2]], tur, "Örnek, gerekçe"])
    uyeler[1].reverse()
    for yol, satirlar in zip((bir, iki), uyeler, strict=True):
        yol.write_text("belge,madde,karar\n" + "".join(satirlar), encoding="utf-8-sig")
    return bir, iki, sistem


def test_elle_hesaplanan_genel_olcutler(girdiler: Girdiler, tmp_path: Path) -> None:
    cikti = tmp_path / "rapor"
    sonuc = degerlendir(*girdiler, cikti)
    assert sonuc == json.loads((cikti / "genel.json").read_text(encoding="utf-8"))
    # Üyelerin YANLIS sayıları 6 ve 5, beklenen uyum 1/2.
    # Sistemin beklenen uyumu kesin kararlarda 54/100, katı değerlendirmede 63/121.
    assert sonuc == {
        "belge_sayisi": 3,
        "kapsam_disi": 0,
        "bootstrap_tekrar": 2000,
        "seed": 42,
        "uye_n": 12,
        "uye_uyum_yuzdesi": 100 * 11 / 12,
        "uye_kappa": 5 / 6,
        "uye_kappa_nedeni": "",
        "uzlasilmayan": 1,
        "n": 11,
        "kararli_n": 10,
        "belirsiz": 1,
        "kapsama": 10 / 11,
        "tp": 2,
        "fn": 2,
        "fp": 1,
        "tn": 5,
        "dogruluk": 7 / 10,
        "precision": 2 / 3,
        "recall": 2 / 4,
        "f1": 4 / 7,
        "kappa": 8 / 23,
        "kappa_nedeni": "",
        "ga95_alt": 1 / 2,
        "ga95_ust": 1,
        "kati_tp": 2,
        "kati_fn": 3,
        "kati_fp": 1,
        "kati_tn": 5,
        "kati_dogruluk": 7 / 11,
        "kati_precision": 2 / 3,
        "kati_recall": 2 / 5,
        "kati_f1": 1 / 2,
        "kati_kappa": 7 / 29,
        "kati_kappa_nedeni": "",
        "kati_ga95_alt": 1 / 2,
        "kati_ga95_ust": 3 / 4,
    }


def test_uzlasma_maddeye_ozel_ve_turler_birlesik(girdiler: Girdiler, tmp_path: Path) -> None:
    degerlendir(*girdiler, tmp_path, tekrar=200)
    belge, no, ad, kase = _csv(tmp_path / "madde_bazinda.csv")
    assert [s["madde"] for s in (belge, no, ad, kase)] == ["0", "1", "2", "19"]
    for onek in ("uye_", "", "kati_"):
        assert belge[onek + "kappa"] == "tanımsız"
        assert "Tek sınıf" in belge[onek + "kappa_nedeni"]
    assert [s["n"] for s in (belge, no, ad, kase)] == ["3", "2", "3", "3"]
    assert float(no["uye_uyum_yuzdesi"]) == 200 / 3
    assert float(no["uye_kappa"]) == 2 / 5
    assert float(no["dogruluk"]) == 1 / 2
    assert float(ad["f1"]) == 2 / 3
    assert float(ad["kappa"]) == 2 / 5
    assert float(kase["kapsama"]) == 2 / 3
    assert float(kase["dogruluk"]) == 1 / 2
    assert float(kase["kati_dogruluk"]) == 1 / 3
    turler = {s["karar_turu"]: s for s in _csv(tmp_path / "tur_bazinda.csv")}
    assert turler["MODEL_PDF"] == {k: v for k, v in kase.items() if k not in ("madde", "baslik")}
    assert turler["MODEL"]["n"] == "3"
    kural = turler["KURAL"]
    assert [int(kural[k]) for k in ("n", "tp", "fn", "fp", "tn")] == [5, 2, 1, 1, 1]
    assert float(kural["dogruluk"]) == 3 / 5
    assert float(kural["f1"]) == 2 / 3
    assert float(kural["kappa"]) == 1 / 6


def test_kapsam_disi_tum_belgeyi_iki_uyumdan_da_cikarir(girdiler: Girdiler, tmp_path: Path) -> None:
    beklenen = degerlendir(*girdiler, tmp_path, tekrar=10)
    with girdiler[2].open("a", encoding="utf-8") as dosya:
        dosya.write("X,1,Numara,YANLIS,KURAL,-\nX,2,Ad & soyad,KAPSAM_DISI,KURAL,-\n")
        dosya.write("X,0,Belge,KAPSAM_DISI,MODEL,-\n")
    for yol in girdiler[:2]:
        with yol.open("a", encoding="utf-8") as dosya:
            dosya.write("X,0,DOGRU\nX,1,DOGRU\nX,2,\n")
    assert degerlendir(*girdiler, tmp_path, tekrar=10) == {**beklenen, "kapsam_disi": 1}


def test_bootstrap_belgeleri_butun_olarak_tekrar_ornekler(
    girdiler: Girdiler, tmp_path: Path
) -> None:
    # Tohum 42 ile ilk iki çekiliş BAA ve ACC. Belge isabetleri 3/3, 2/4, 2/3.
    ilk = degerlendir(*girdiler, tmp_path, tekrar=2, seed=42)
    assert ilk == degerlendir(*girdiler, tmp_path, tekrar=2, seed=42)
    alt, ust = 7 / 9, 8 / 10
    assert ilk["ga95_alt"] == pytest.approx(alt + 0.025 * (ust - alt))
    assert ilk["ga95_ust"] == pytest.approx(ust - 0.025 * (ust - alt))
    assert degerlendir(*girdiler, tmp_path, tekrar=2, seed=7)["ga95_alt"] != ilk["ga95_alt"]


def test_belirsiz_ve_uzlasmasiz_maddeler(girdiler: Girdiler, tmp_path: Path) -> None:
    bir, iki, sistem = girdiler
    bir.write_text("belge,madde,karar\nA,1,DOGRU\nA,2,DOGRU\n", encoding="utf-8")
    iki.write_text("belge,madde,karar\nA,1,DOGRU\nA,2,YANLIS\n", encoding="utf-8")
    sistem.write_text(
        "belge,madde,baslik,karar,karar_turu,gerekce\n"
        "A,1,Numara,BELIRSIZ,KURAL,-\nA,2,Ad,DOGRU,KURAL,-\n",
        encoding="utf-8",
    )
    sonuc = degerlendir(*girdiler, tmp_path, tekrar=1)
    assert sonuc["kararli_n"] == sonuc["kapsama"] == sonuc["kati_dogruluk"] == 0
    assert sonuc["dogruluk"] == sonuc["kappa"] == sonuc["ga95_alt"] == "tanımsız"
    assert sonuc["kati_fp"] == 1
    assert sonuc["kati_ga95_ust"] == 0
    _, ad = _csv(tmp_path / "madde_bazinda.csv")
    assert ad["n"] == "0" and ad["uzlasilmayan"] == "1"
    assert ad["kapsama"] == ad["kati_dogruluk"] == "tanımsız"


def test_sablon_iki_uyeye_etkin_maddeleri_yazar_ve_kararlari_korur(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    komut = ["sablon", "--belgeler", "001.pdf,002", "003.etiket.json"]
    cli.main(komut)
    bir, iki = tmp_path / "uye1.csv", tmp_path / "uye2.csv"
    assert (
        _csv(bir)
        == _csv(iki)
        == [
            {"belge": belge, "madde": str(madde), "karar": ""}
            for belge in ("001", "002", "003")
            for madde in (*range(23), 25, 26)
        ]
    )
    bir.write_text("belge,madde,karar\n001,0,DOGRU\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        cli.main(komut)
    assert _csv(bir)[0]["karar"] == "DOGRU"
    with pytest.raises(SystemExit):
        cli.main(["sablon", "--belgeler", "001", "001.pdf", "--cikti", "tekrar"])
    assert not (tmp_path / "tekrar").exists()


def test_degerlendir_komutu_ve_makale_tablolari(
    girdiler: Girdiler, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cikti = tmp_path / "rapor"
    cli.main(
        [
            "degerlendir",
            "--uye1",
            str(girdiler[0]),
            "--uye2",
            str(girdiler[1]),
            "--sonuclar",
            str(girdiler[2]),
            "--cikti",
            str(cikti),
            "--bootstrap",
            "2000",
            "--seed",
            "7",
        ]
    )
    assert "uzlaşılan=11" in capsys.readouterr().out
    assert {p.name for p in cikti.iterdir()} == {
        "genel.json",
        "madde_bazinda.csv",
        "tur_bazinda.csv",
        "tablolar.md",
        "tablolar.tex",
    }
    assert json.loads((cikti / "genel.json").read_text(encoding="utf-8"))["seed"] == 7
    md = (cikti / "tablolar.md").read_text(encoding="utf-8")
    tex = (cikti / "tablolar.tex").read_text(encoding="utf-8")
    assert "| Genel | 10 | 0.700 [0.500, 1.000] | 0.571 | 0.348 |" in md
    assert "| Genel | 11 | 0.636 [0.500, 0.750] | 0.500 | 0.241 |" in md
    assert "| Genel | 12 | 91.667 | 0.833 |" in md
    assert r"Kaşe_1 \| %" in md
    assert r"Kaşe\_1 | \%" in tex and r"Ad \& soyad" in tex and r"MODEL\_PDF" in tex
    assert tex.count(r"\begin{longtable}") == tex.count(r"\end{longtable}") == 3
    assert r"Genel & 10 & 0.700 [0.500, 1.000] & 0.571 & 0.348 \\" in tex
    for tablo in (md, tex):
        assert "tanımsız" in tablo and "tek sınıf" in tablo
        assert "Örnek, gerekçe" not in tablo


@pytest.mark.parametrize(
    ("ek", "hata"),
    [
        ("A,1,DOGRU", "tekrarlı"),
        ("X,1,YANLIS", "eşleşmiyor"),
        ("X,1,BELIRSIZ", "geçersiz karar"),
        ("X,1,", "geçersiz karar"),
        ("X,23,DOGRU", "geçersiz madde"),
        ("X,2", "geçersiz CSV"),
    ],
)
def test_gecersiz_uye_csv_rapora_girmez(
    girdiler: Girdiler, tmp_path: Path, ek: str, hata: str
) -> None:
    with girdiler[0].open("a", encoding="utf-8") as dosya:
        dosya.write(ek + "\n")
    with pytest.raises(ValueError, match=hata):
        degerlendir(*girdiler, tmp_path / "rapor")
    assert not (tmp_path / "rapor").exists()


def test_gecersiz_tekrar_ve_kapsam_karari(girdiler: Girdiler, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="pozitif"):
        degerlendir(*girdiler, tmp_path, tekrar=0)
    sistem = girdiler[2]
    veri = sistem.read_text(encoding="utf-8").replace("BELIRSIZ", "KAPSAM_DISI")
    sistem.write_text(veri, encoding="utf-8")
    with pytest.raises(ValueError, match="madde 0"):
        degerlendir(*girdiler, tmp_path)


def test_tumu_kapsam_disi_ise_bos_rapor(girdiler: Girdiler, tmp_path: Path) -> None:
    sistem = girdiler[2]
    veri = sistem.read_text(encoding="utf-8").replace("Belge,DOGRU", "Belge,KAPSAM_DISI")
    sistem.write_text(veri, encoding="utf-8")
    sonuc = degerlendir(*girdiler, tmp_path)
    assert sonuc["kapsam_disi"] == 3
    assert sonuc["belge_sayisi"] == sonuc["uye_n"] == sonuc["n"] == 0
    assert sonuc["kappa"] == sonuc["kati_kappa"] == sonuc["uye_kappa"] == "tanımsız"
    assert _csv(tmp_path / "madde_bazinda.csv") == []


def test_rapor_uye_csv_uzerine_yazilmaz(girdiler: Girdiler, tmp_path: Path) -> None:
    once = girdiler[0].read_bytes()
    (tmp_path / "tablolar.tex").symlink_to(girdiler[0])
    with pytest.raises(ValueError, match="çakışıyor"):
        degerlendir(*girdiler, tmp_path)
    assert girdiler[0].read_bytes() == once
    assert not (tmp_path / "genel.json").exists()


def test_sistem_karar_turu_dogrulanir(girdiler: Girdiler, tmp_path: Path) -> None:
    sistem = girdiler[2]
    veri = sistem.read_text(encoding="utf-8").replace("MODEL_PDF", "BILINMIYOR")
    sistem.write_text(veri, encoding="utf-8")
    with pytest.raises(ValueError, match="geçersiz karar türü"):
        degerlendir(*girdiler, tmp_path)
