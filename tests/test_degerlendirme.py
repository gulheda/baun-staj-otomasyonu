import csv
import json
from pathlib import Path

import pytest

from staj_denetim import cli
from staj_denetim.degerlendirme import degerlendir

type Girdiler = tuple[Path, Path, Path]
MADDELER = (*range(23), 25, 26)


def _csv(yol: Path) -> list[dict[str, str]]:
    with yol.open(encoding="utf-8-sig", newline="") as dosya:
        return list(csv.DictReader(dosya))


def _yaz(yol: Path, satirlar: list[dict[str, str]]) -> None:
    with yol.open("w", encoding="utf-8", newline="") as dosya:
        yazici = csv.DictWriter(dosya, fieldnames=list(satirlar[0]))
        yazici.writeheader()
        yazici.writerows(satirlar)


@pytest.fixture
def girdiler(tmp_path: Path) -> Girdiler:
    # Her üçlü sırasıyla üye 1, üye 2 ve sistem. Yalnız C/1'de anlaşmazlık var.
    kararlar = {"D": "DOGRU", "Y": "YANLIS", "B": "BELIRSIZ"}
    ornek = [
        (0, "Belge", "MODEL", ("DDD", "DDD", "DDD")),
        (1, "Numara", "KURAL", ("YYY", "DDY", "YDD")),
        (2, "Ad & soyad", "KURAL", ("DDD", "YYD", "YYY")),
        (3, "Kimlik", "KURAL", ("DDD", "YYD", "DDD")),
        (19, "Kaşe_1 | %", "MODEL_PDF", ("YYB", "DDD", "YYD")),
    ]
    for m in MADDELER:
        if m not in (0, 1, 2, 3, 19):
            tur = "MODEL" if m in (9, 10, 25) else "MODEL_PDF" if m in (20, 22) else "KURAL"
            ornek.append((m, f"Madde {m}", tur, ("DDD", "DDD", "DDD")))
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
    # Üyeler için beklenen uyum (7×6 + 68×69)/75².
    # Kapsanan kararlarda beklenen uyum (5×3 + 68×70)/73².
    assert sonuc == {
        "belge_sayisi": 3,
        "kapsam_disi": 0,
        "bootstrap_tekrar": 2000,
        "seed": 42,
        "uye_n": 75,
        "uye_uyum_yuzdesi": 100 * 74 / 75,
        "uye_kappa": 816 / 891,
        "uye_kappa_nedeni": "",
        "uzlasilmayan": 1,
        "n": 74,
        "kararli_n": 73,
        "belirsiz": 1,
        "kapsama": 73 / 74,
        "tp": 2,
        "fn": 3,
        "fp": 1,
        "tn": 67,
        "dogruluk": 69 / 73,
        "precision": 2 / 3,
        "recall": 2 / 5,
        "f1": 4 / 8,
        "kapsanan_kappa": 262 / 554,
        "kapsanan_kappa_nedeni": "",
        "ga95_alt": pytest.approx(22 / 25),
        "ga95_ust": 1,
        "kati_dogruluk": 69 / 74,
        "kati_ga95_alt": pytest.approx(22 / 25),
        "kati_ga95_ust": pytest.approx(24 / 25),
    }


def test_uzlasma_maddeye_ozel_ve_turler_birlesik(girdiler: Girdiler, tmp_path: Path) -> None:
    degerlendir(*girdiler, tmp_path, tekrar=200)
    maddeler = _csv(tmp_path / "madde_bazinda.csv")
    assert tuple(int(s["madde"]) for s in maddeler) == MADDELER
    belge, no, ad, kase = (maddeler[m] for m in (0, 1, 2, 19))
    for onek in ("uye_", "kapsanan_"):
        assert belge[onek + "kappa"] == "tanımsız"
        assert "Tek sınıf" in belge[onek + "kappa_nedeni"]
    assert [s["n"] for s in (belge, no, ad, kase)] == ["3", "2", "3", "3"]
    assert float(no["uye_uyum_yuzdesi"]) == 200 / 3
    assert float(no["uye_kappa"]) == 2 / 5
    assert float(no["dogruluk"]) == 1 / 2
    assert float(ad["f1"]) == 2 / 3
    assert float(ad["kapsanan_kappa"]) == 2 / 5
    assert float(kase["kapsama"]) == 2 / 3
    assert float(kase["dogruluk"]) == 1 / 2
    assert float(kase["kati_dogruluk"]) == 1 / 3
    turler = {s["karar_turu"]: s for s in _csv(tmp_path / "tur_bazinda.csv")}
    assert float(turler["MODEL_PDF"]["dogruluk"]) == 7 / 8
    assert float(turler["MODEL_PDF"]["kati_dogruluk"]) == 7 / 9
    assert turler["MODEL"]["n"] == "12"
    kural = turler["KURAL"]
    assert [int(kural[k]) for k in ("n", "tp", "fn", "fp", "tn")] == [53, 2, 2, 1, 48]
    assert float(kural["dogruluk"]) == 50 / 53
    assert float(kural["f1"]) == 4 / 7
    assert float(kural["kapsanan_kappa"]) == 188 / 347
    for satir in (kase, kural):
        assert {k for k in satir if k.startswith("kati_")} == {
            "kati_dogruluk",
            "kati_ga95_alt",
            "kati_ga95_ust",
        }


def test_madde_ve_tur_precision_recall_ve_guven_araligi(
    girdiler: Girdiler, tmp_path: Path
) -> None:
    degerlendir(*girdiler, tmp_path, tekrar=2, seed=42)
    maddeler = _csv(tmp_path / "madde_bazinda.csv")
    turler = {s["karar_turu"]: s for s in _csv(tmp_path / "tur_bazinda.csv")}
    ad, kural = maddeler[2], turler["KURAL"]
    # Tohum 42 ile BAA ve ACC seçilir. Madde 2 isabetleri A, B, C için 1, 0, 1.
    # KURAL isabetleri 18/18, 15/18, 17/17. İki örneğin doğruluğu 51/54 ve 52/52.
    assert float(ad["precision"]) == 1
    assert float(ad["recall"]) == 1 / 2
    assert float(ad["ga95_alt"]) == pytest.approx(2 / 3 + 0.025 / 3)
    assert float(ad["ga95_ust"]) == pytest.approx(1 - 0.025 / 3)
    assert float(kural["precision"]) == 2 / 3
    assert float(kural["recall"]) == 2 / 4
    assert float(kural["ga95_alt"]) == pytest.approx(51 / 54 + 0.025 * 3 / 54)
    assert float(kural["ga95_ust"]) == pytest.approx(1 - 0.025 * 3 / 54)
    # A/19 belirsiz. Katı doğruluk BAA ve ACC için maddede 1/3 ve 0, türde 7/9 ve 6/9.
    kase, pdf = maddeler[19], turler["MODEL_PDF"]
    assert float(kase["kati_ga95_alt"]) == pytest.approx(0.025 / 3)
    assert float(kase["kati_ga95_ust"]) == pytest.approx(0.975 / 3)
    assert float(pdf["kati_ga95_alt"]) == pytest.approx(6 / 9 + 0.025 / 9)
    assert float(pdf["kati_ga95_ust"]) == pytest.approx(7 / 9 - 0.025 / 9)


def test_kapsam_disi_tum_belgeyi_iki_uyumdan_da_cikarir(girdiler: Girdiler, tmp_path: Path) -> None:
    beklenen = degerlendir(*girdiler, tmp_path, tekrar=10)
    for yol in girdiler:
        satirlar = _csv(yol)
        ek = [{**s, "belge": "X"} for s in satirlar if s["belge"] == "A"]
        for s in ek:
            if yol == girdiler[2] and s["madde"] == "0":
                s["karar"] = "KAPSAM_DISI"
            elif yol != girdiler[2]:
                s["karar"] = ""
        _yaz(yol, satirlar + ek)
    assert degerlendir(*girdiler, tmp_path, tekrar=10) == {**beklenen, "kapsam_disi": 1}


def test_bootstrap_belgeleri_butun_olarak_tekrar_ornekler(
    girdiler: Girdiler, tmp_path: Path
) -> None:
    # Tohum 42 ile ilk iki çekiliş BAA ve ACC. Belge isabetleri 24/24, 22/25, 23/24.
    ilk = degerlendir(*girdiler, tmp_path, tekrar=2, seed=42)
    assert ilk == degerlendir(*girdiler, tmp_path, tekrar=2, seed=42)
    alt, ust = 70 / 73, 70 / 72
    assert ilk["ga95_alt"] == pytest.approx(alt + 0.025 * (ust - alt))
    assert ilk["ga95_ust"] == pytest.approx(ust - 0.025 * (ust - alt))
    assert degerlendir(*girdiler, tmp_path, tekrar=2, seed=7)["ga95_alt"] != ilk["ga95_alt"]


def test_belirsiz_ve_uzlasmasiz_maddeler(girdiler: Girdiler, tmp_path: Path) -> None:
    for i, yol in enumerate(girdiler):
        satirlar = _csv(yol)
        for s in satirlar:
            s["karar"] = ("DOGRU", "DOGRU", "BELIRSIZ")[i]
            if i == 1 and s["madde"] == "2":
                s["karar"] = "YANLIS"
        _yaz(yol, satirlar)
    sonuc = degerlendir(*girdiler, tmp_path, tekrar=1)
    assert sonuc["kararli_n"] == sonuc["kapsama"] == sonuc["kati_dogruluk"] == 0
    assert sonuc["dogruluk"] == sonuc["kapsanan_kappa"] == sonuc["ga95_alt"] == "tanımsız"
    assert sonuc["belirsiz"] == 72
    assert sonuc["tp"] == sonuc["fn"] == sonuc["fp"] == sonuc["tn"] == 0
    assert sonuc["kati_ga95_ust"] == 0
    ad = _csv(tmp_path / "madde_bazinda.csv")[2]
    assert ad["n"] == "0" and ad["uzlasilmayan"] == "3"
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
            for madde in MADDELER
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
    assert "uzlaşılan=74" in capsys.readouterr().out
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
    assert "| Genel | 73 | 0.945 [0.880, 1.000] | 0.500 | 0.473 |" in md
    assert "| Genel | 74 | 0.932 [0.880, 0.960] | 0.986 |" in md
    assert "| Genel | 75 | 98.667 | 0.916 |" in md
    assert r"Kaşe_1 \| %" in md
    assert r"Kaşe\_1 | \%" in tex and r"Ad \& soyad" in tex and r"MODEL\_PDF" in tex
    assert tex.count(r"\begin{longtable}") == tex.count(r"\end{longtable}") == 3
    assert r"Genel & 73 & 0.945 [0.880, 1.000] & 0.500 & 0.473 \\" in tex
    assert r"Genel & 74 & 0.932 [0.880, 0.960] & 0.986 \\" in tex
    for tablo in (md, tex):
        assert "Kappa (kapsanan)" in tablo
        kati = tablo.split("katı değerlendirme")[1].split("İki komisyon")[0]
        assert "Kapsama" in kati and "Kappa" not in kati and "F1" not in kati
        assert "tanımsız" in tablo and "tek sınıf" in tablo
        assert "Örnek, gerekçe" not in tablo


@pytest.mark.parametrize("dosyalar", [(0,), (1,), (2,), (0, 1, 2)])
@pytest.mark.parametrize("madde", ["0", "26"])
def test_eksik_madde_raporu_durdurur(
    girdiler: Girdiler, tmp_path: Path, dosyalar: tuple[int, ...], madde: str
) -> None:
    for i in dosyalar:
        yol = girdiler[i]
        _yaz(yol, [s for s in _csv(yol) if (s["belge"], s["madde"]) != ("B", madde)])
    with pytest.raises(ValueError, match=rf"B için madde {madde} eksik") as hata:
        degerlendir(*girdiler, tmp_path / "rapor")
    assert any(girdiler[i].name in str(hata.value) for i in dosyalar)
    assert not (tmp_path / "rapor").exists()


def test_kapsam_disi_belgede_de_tum_maddeler_aranir(girdiler: Girdiler, tmp_path: Path) -> None:
    bir, _, sistem = girdiler
    veri = sistem.read_text(encoding="utf-8").replace("A,0,Belge,DOGRU", "A,0,Belge,KAPSAM_DISI")
    sistem.write_text(veri, encoding="utf-8")
    _yaz(bir, [s for s in _csv(bir) if (s["belge"], s["madde"]) != ("A", "19")])
    with pytest.raises(ValueError, match="A için madde 19 eksik"):
        degerlendir(*girdiler, tmp_path)


@pytest.mark.parametrize(
    ("ek", "hata"),
    [
        ("A,1,DOGRU", "tekrarlı"),
        ("X,1,YANLIS", "X için madde 0 eksik"),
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
    assert sonuc["kapsanan_kappa"] == sonuc["uye_kappa"] == "tanımsız"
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
