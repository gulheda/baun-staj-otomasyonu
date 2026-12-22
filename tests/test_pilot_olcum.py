import csv
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from staj_denetim.ayarlar import GuvenlikHatasi
from staj_denetim.cli import main
from staj_denetim.pilot_olcum import pilot_karsilastir

_BETIK = Path(__file__).resolve().parents[1] / "scripts" / "pilot.sh"


@pytest.fixture
def karsilastirma(tmp_path: Path) -> tuple[list[str], Path]:
    model, etiket, cikti = (tmp_path / ad for ad in ("model", "etiket", "olcum"))
    model.mkdir()
    etiket.mkdir()
    baslik = "belge,madde,baslik,karar,karar_turu,gerekce\n"
    (model / "sonuclar.csv").write_text(
        baslik
        + """A,1,Başlık,DOGRU,KURAL,Uygun.
B,1,Başlık,BELIRSIZ,KURAL,"Alan okunamadı, yeniden bakın."
C,1,Başlık,YANLIS,KURAL,Eksik.
D,1,Başlık,DOGRU,KURAL,Uygun.
E,1,Başlık,YANLIS,KURAL,Eksik.
A,2,Başlık,BELIRSIZ,MODEL,Okunamadı.
B,2,Başlık,DOGRU,MODEL,Var.
A,3,Başlık,DOGRU,KURAL,Uygun.
A,4,Başlık,KAPSAM_DISI,KURAL,Kapsam dışı.
A,5,Başlık,DOGRU,KURAL,Uygun.
E,6,Başlık,DOGRU,KURAL,Uygun.
""",
        encoding="utf-8",
    )
    (etiket / "sonuclar.csv").write_text(
        baslik
        + """E,6,Başlık,DOGRU,KURAL,Uygun.
A,5,Başlık,DOGRU,KURAL,Uygun.
A,4,Başlık,KAPSAM_DISI,KURAL,Kapsam dışı.
A,3,Başlık,YANLIS,KURAL,Eksik.
B,2,Başlık,YANLIS,MODEL,Yok.
A,2,Başlık,BELIRSIZ,MODEL,Okunamadı.
E,1,Başlık,YANLIS,KURAL,Eksik.
D,1,Başlık,DOGRU,KURAL,Uygun.
C,1,Başlık,YANLIS,KURAL,Eksik.
B,1,Başlık,DOGRU,KURAL,Uygun.
A,1,Başlık,DOGRU,KURAL,Uygun.
""",
        encoding="utf-8",
    )
    return [
        "pilot-karsilastir",
        "--model",
        str(model),
        "--etiket",
        str(etiket),
        "--cikti",
        str(cikti),
    ], cikti


def _maddeler(cikti: Path) -> dict[int, dict[str, str]]:
    with (cikti / "pilot_madde.csv").open(encoding="utf-8", newline="") as dosya:
        return {int(satir["madde"]): satir for satir in csv.DictReader(dosya)}


def test_pilot_uyum_belirsizlik_uyusmazlik_ve_ozet(karsilastirma: tuple[list[str], Path]) -> None:
    komut, cikti = karsilastirma
    model = Path(komut[2])
    for belge, sure in (("A", 2.5), ("B", 0), ("E", 6.5), ("artakalan", 100)):
        (model / f"{belge}.json").write_text(
            json.dumps({"belge_kimligi": belge, "iz": {"sure_saniye": sure}}), encoding="utf-8"
        )
    main(komut)

    maddeler = _maddeler(cikti)
    assert list(maddeler) == [1, 2, 3, 4, 5, 6]
    bir = maddeler[1]
    assert int(bir["n"]) == 5
    assert float(bir["uyum_orani"]) == 0.8
    assert float(bir["belirsiz_orani"]) == 0.2
    assert bir["sinif"] == "dikkat"
    assert json.loads(bir["uyusmazliklar"]) == [
        {
            "belge": "B",
            "madde": 1,
            "model_karar": "BELIRSIZ",
            "etiket_karar": "DOGRU",
            "model_gerekce": "Alan okunamadı, yeniden bakın.",
            "etiket_gerekce": "Uygun.",
        }
    ]
    assert maddeler[2]["sinif"] == "güvenilmez"
    assert float(maddeler[2]["uyum_orani"]) == float(maddeler[2]["belirsiz_orani"]) == 0.5
    assert json.loads(maddeler[2]["uyusmazliklar"])[0]["belge"] == "B"
    assert maddeler[4]["sinif"] == "güvenilir"
    assert json.loads(maddeler[4]["uyusmazliklar"]) == []

    ozet = (cikti / "pilot_ozet.md").read_text(encoding="utf-8")
    assert "3.00 saniye (3/5 belge)" in ozet
    assert "3 güvenilir, 1 dikkat, 2 güvenilmez" in ozet
    tablo_sutunlari = [
        satir.split("|")[1].strip() for satir in ozet.splitlines() if satir.startswith("|")
    ]
    assert [madde for madde in tablo_sutunlari if madde.isdecimal()] == ["3", "2", "1", "4", "5"]


def test_pilot_ozel_esik_ve_iz_olmadan_csv(karsilastirma: tuple[list[str], Path]) -> None:
    komut, cikti = karsilastirma
    main([*komut, "--guvenilir-esik", "0.8", "--dikkat-esik", "0.5"])
    maddeler = _maddeler(cikti)
    assert [maddeler[madde]["sinif"] for madde in (1, 2, 3)] == [
        "güvenilir",
        "dikkat",
        "güvenilmez",
    ]
    assert "ölçüm yok (0/5 belge)" in (cikti / "pilot_ozet.md").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("durum", "mesaj"),
    [("eksik", "madde 6 eksik"), ("tekrar", "tekrarlı belge ve madde"), ("eşik", "Eşikler")],
)
def test_pilot_gecersiz_girdide_rapor_yazmaz(
    karsilastirma: tuple[list[str], Path],
    capsys: pytest.CaptureFixture[str],
    durum: str,
    mesaj: str,
) -> None:
    komut, cikti = karsilastirma
    etiket = Path(komut[4]) / "sonuclar.csv"
    satirlar = etiket.read_text(encoding="utf-8").splitlines(keepends=True)
    if durum == "eksik":
        etiket.write_text("".join([satirlar[0], *satirlar[2:]]), encoding="utf-8")
    elif durum == "tekrar":
        etiket.write_text("".join([*satirlar, satirlar[1]]), encoding="utf-8")
    else:
        komut.extend(("--guvenilir-esik", "0.7"))

    with pytest.raises(SystemExit) as hata:
        main(komut)
    assert hata.value.code == 2
    assert mesaj in capsys.readouterr().err
    assert not cikti.exists()


@pytest.mark.parametrize(
    ("dizin", "ad"),
    [
        ("model", "sonuclar.csv"),
        ("etiket", "sonuclar.csv"),
        ("model", "A.json"),
        ("olcum", "pilot_madde.csv"),
        ("olcum", "pilot_ozet.md"),
    ],
)
def test_sentetik_pilot_gercek_dosyaya_giden_bagi_reddeder(
    karsilastirma: tuple[list[str], Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    dizin: str,
    ad: str,
) -> None:
    _, cikti = karsilastirma
    yol = tmp_path / dizin / ad
    yol.parent.mkdir(exist_ok=True)
    yol.unlink(missing_ok=True)
    # Hedef mevcut olmasa da çözülmüş yol engellenmeli.
    yol.symlink_to(tmp_path / "gercek" / ad)
    monkeypatch.setenv("STAJ_SENTETIK_MOD", "1")

    with pytest.raises(GuvenlikHatasi, match="gercek klasöründeki"):
        pilot_karsilastir(tmp_path / "model", tmp_path / "etiket", cikti)
    assert not (cikti / "pilot_madde.csv").exists()
    assert not (cikti / "pilot_ozet.md").exists()


def test_pilot_betigi_sozdizimi_ve_yardim(tmp_path: Path) -> None:
    subprocess.run(["/bin/bash", "-n", _BETIK], check=True)
    sonuc = subprocess.run(
        ["/bin/bash", _BETIK, "--yardim"],
        cwd=tmp_path,
        env={"PATH": "/bin:/usr/bin"},
        check=True,
        capture_output=True,
        text=True,
    )
    assert "Sentetik pilot" in sonuc.stdout
    assert "Gerçek belge değerlendirmesi" in sonuc.stdout
    assert "FileVault" in sonuc.stdout
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("asama", "adres", "yanit", "mesaj"),
    [
        ("b", "http://localhost:11434", "hayır\n", "Onay verilmedi"),
        ("b", "http://localhost:1234", "", "Onay verilmedi"),
        ("b", "http://192.168.0.1:11434", "evet\n", "yerel bir HTTP(S) adresi"),
        ("b", "http://localhost:11434@sunucu.example.test", "evet\n", "yerel bir HTTP(S) adresi"),
        ("b", "http://127.0.0.1:11434", "evet\n", "sunucu adı localhost"),
        ("a", "https://sunucu.example.test", "evet\n", "yerel bir HTTP(S) adresi"),
    ],
)
def test_pilot_betigi_onay_ve_adres_kapilari(
    tmp_path: Path, asama: str, adres: str, yanit: str, mesaj: str
) -> None:
    sonuc = subprocess.run(
        ["/bin/bash", _BETIK, asama],
        cwd=tmp_path,
        env=os.environ | {"STAJ_MODEL_URL": adres, "STAJ_MODEL_ADI": "ornek-model"},
        input=yanit,
        capture_output=True,
        text=True,
        check=False,
    )
    assert sonuc.returncode == 1
    assert mesaj in sonuc.stderr
    assert "Gerekli araçlar" not in sonuc.stderr
    assert list(tmp_path.iterdir()) == []


@pytest.fixture
def sahte_pilot(tmp_path: Path) -> tuple[Path, dict[str, str], Path]:
    betik = tmp_path / "scripts" / "pilot.sh"
    betik.parent.mkdir()
    betik.write_bytes(_BETIK.read_bytes())
    araclar = tmp_path / "bin"
    araclar.mkdir()
    gunluk = tmp_path / "komutlar.jsonl"
    sahte_arac = tmp_path / "sahte_arac.py"
    sahte_arac.write_text(
        """
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

arac, *argumanlar = sys.argv[1:]
with Path(os.environ["PILOT_TEST_GUNLUK"]).open("a", encoding="utf-8") as dosya:
    print(json.dumps([arac, *argumanlar]), file=dosya)

if arac == "fdesetup":
    print("FileVault is On.")
elif arac == "bash" and argumanlar == ["scripts/docx_pdf.sh"]:
    if hedef := os.environ.get("PILOT_TEST_ETIKET_HEDEFI"):
        Path("veri/sentetik/uretilen/002.etiket.json").symlink_to(hedef)
elif arac == "uv":
    if argumanlar[:3] == ["run", "python", "-"] and len(argumanlar) > 3:
        sys.argv = argumanlar[2:]
        exec(compile(sys.stdin.read(), "<pilot.sh>", "exec"))
    elif argumanlar[:2] == ["run", "staj-denetim"]:
        komut = argumanlar[2]
        if komut == "sablon" or (komut == "denetle" and argumanlar[3] == "veri/gercek"):
            from staj_denetim import cli
            from staj_denetim.sonuc import BelgeDenetimSonucu, Karar, KararTuru, KuralSonucu

            def sahte_denetim(girdiler, istemci, bugun):
                return [
                    BelgeDenetimSonucu(
                        belge_kimligi=girdi.belge_kimligi,
                        sonuclar=[KuralSonucu(
                            madde=1, baslik="Örnek", karar=Karar.DOGRU,
                            karar_turu=KararTuru.KURAL, gerekce="Sentetik sonuç.",
                        )],
                    )
                    for girdi in girdiler
                ]

            assert "STAJ_SENTETIK_MOD" not in os.environ
            with patch.object(cli, "toplu_denetle", sahte_denetim), patch.object(
                cli, "OpenAIUyumluIstemci"
            ):
                cli.main(argumanlar[2:])
else:
    raise SystemExit(f"Beklenmeyen araç çağrısı {arac}")
""",
        encoding="utf-8",
    )
    for ad in ("uv", "ollama", "fdesetup", "soffice", "bash"):
        yol = araclar / ad
        yol.write_text(
            '#!/bin/sh\nexec "$PILOT_TEST_PYTHON" "$PILOT_TEST_ARAC" "${0##*/}" "$@"\n',
            encoding="utf-8",
        )
        yol.chmod(0o755)
    ortam = {
        "PATH": f"{araclar}:/bin:/usr/bin",
        "PILOT_TEST_PYTHON": sys.executable,
        "PILOT_TEST_ARAC": str(sahte_arac),
        "PILOT_TEST_GUNLUK": str(gunluk),
        "STAJ_MODEL_URL": "http://localhost:11434",
        "STAJ_MODEL_ADI": "ornek-model",
        "STAJ_SENTETIK_MOD": "1",
        "LC_ALL": "C",
    }
    return betik, ortam, gunluk


def _pilotu_calistir(
    betik: Path, ortam: dict[str, str], asama: str, onay_sayisi: int
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["/bin/bash", betik, asama],
        cwd=betik.parent.parent,
        env=ortam,
        input="evet\n" * onay_sayisi,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )


def _komutlar(gunluk: Path) -> list[list[str]]:
    return [json.loads(satir) for satir in gunluk.read_text(encoding="utf-8").splitlines()]


_ARAC_KONTROLLERI = [
    ["uv", "run", "staj-denetim", "--help"],
    ["fdesetup", "status"],
    ["uv", "run", "python", "-"],
]
_SENTETIK_GIRDI = "veri/sentetik/uretilen"
_SENTETIK_CIKTI = "veri/sentetik/deneme_cikti"
_YOL_KONTROLU = ["uv", "run", "python", "-", _SENTETIK_GIRDI, _SENTETIK_CIKTI]
_URETIM_KOMUTU = [
    "uv", "run", "python", "scripts/sentetik_uret.py", "--adet", "40", "--tohum", "42",
]


@pytest.mark.parametrize(("asama", "onay_sayisi"), [("a", 2), ("b", 3)])
def test_pilot_belge_islemeye_onaydan_once_baslamaz(
    tmp_path: Path, sahte_pilot: tuple[Path, dict[str, str], Path], asama: str, onay_sayisi: int
) -> None:
    betik, ortam, gunluk = sahte_pilot

    sonuc = _pilotu_calistir(betik, ortam, asama, onay_sayisi)

    assert sonuc.returncode == 1
    assert "Onay verilmedi" in sonuc.stderr
    assert _komutlar(gunluk) == _ARAC_KONTROLLERI
    assert not (tmp_path / "veri").exists()


def test_asama_a_onaydan_sonra_komutlari_sirayla_calistirir(
    tmp_path: Path, sahte_pilot: tuple[Path, dict[str, str], Path]
) -> None:
    betik, ortam, gunluk = sahte_pilot
    girdi = tmp_path / _SENTETIK_GIRDI
    girdi.mkdir(parents=True)
    (girdi / "001.etiket.json").write_text('{"yukleme_tarihi": "2026-07-10"}', encoding="utf-8")
    tarih_csv = f"{_SENTETIK_GIRDI}/yukleme_tarihleri.csv"

    sonuc = _pilotu_calistir(betik, ortam, "a", 7)

    assert sonuc.returncode == 0, sonuc.stderr
    assert (tmp_path / tarih_csv).read_text(encoding="utf-8") == "belge,tarih\n001,2026-07-10\n"
    assert _komutlar(gunluk) == [
        *_ARAC_KONTROLLERI,
        [*_YOL_KONTROLU, "kontrol"],
        _URETIM_KOMUTU,
        [*_YOL_KONTROLU, "kontrol"],
        ["bash", "scripts/docx_pdf.sh"],
        [*_YOL_KONTROLU, "tarihleri-yaz"],
        [
            "uv", "run", "staj-denetim", "denetle", _SENTETIK_GIRDI, "--alan-kaynagi", "model",
            "--yukleme-tarihleri", tarih_csv, "--cikti", f"{_SENTETIK_CIKTI}/model",
        ],
        [
            "uv", "run", "staj-denetim", "denetle", _SENTETIK_GIRDI, "--alan-kaynagi", "etiket",
            "--cikti", f"{_SENTETIK_CIKTI}/etiket",
        ],
        [
            "uv", "run", "staj-denetim", "pilot-karsilastir", "--model", f"{_SENTETIK_CIKTI}/model",
            "--etiket", f"{_SENTETIK_CIKTI}/etiket", "--cikti", f"{_SENTETIK_CIKTI}/olcum",
        ],
    ]


@pytest.mark.parametrize(
    "bag", ["etiket", "docx", "pdf", "sablon", "tarih_csv", "girdi", "yeni_etiket"]
)
def test_asama_a_guvensiz_dosyalardan_once_durur(
    tmp_path: Path, sahte_pilot: tuple[Path, dict[str, str], Path], bag: str
) -> None:
    betik, ortam, gunluk = sahte_pilot
    girdi = tmp_path / _SENTETIK_GIRDI
    girdi.parent.mkdir(parents=True)
    gercek = tmp_path / "gercek"
    tarih_csv = girdi / "yukleme_tarihleri.csv"
    if bag == "girdi":
        girdi.symlink_to(gercek, target_is_directory=True)
    elif bag == "sablon":
        sablon = tmp_path / "sablonlar" / "KDYS.FR.0296.docx"
        sablon.parent.mkdir()
        sablon.symlink_to(gercek / sablon.name)
    else:
        girdi.mkdir()
        if bag == "tarih_csv":
            # Sentetik bir konuma yönlenen bağ da CSV hedefi olamaz.
            tarih_csv.symlink_to(tmp_path / "dokunulmamali.csv")
        elif bag == "yeni_etiket":
            ortam["PILOT_TEST_ETIKET_HEDEFI"] = str(gercek / "etiket.json")
        else:
            uzanti = "etiket.json" if bag == "etiket" else bag
            (girdi / f"001.{uzanti}").symlink_to(gercek / f"hedef.{uzanti}")

    sonuc = _pilotu_calistir(betik, ortam, "a", 7)

    assert sonuc.returncode == 1
    mesaj = (
        "yukleme_tarihleri.csv sembolik bağ olamaz" if bag == "tarih_csv" else "gercek klasöründeki"
    )
    assert mesaj in sonuc.stderr
    assert not tarih_csv.exists()
    if bag == "yeni_etiket":
        assert _komutlar(gunluk)[-1] == [*_YOL_KONTROLU, "tarihleri-yaz"]
    else:
        assert _komutlar(gunluk) == [*_ARAC_KONTROLLERI, [*_YOL_KONTROLU, "kontrol"]]


def test_asama_b_onaydan_sonra_komut_sirasi_ve_belge_kimlikleri(
    tmp_path: Path, sahte_pilot: tuple[Path, dict[str, str], Path]
) -> None:
    betik, ortam, gunluk = sahte_pilot
    girdi = "veri/gercek"
    cikti = f"{girdi}/cikti"
    tarih_csv = f"{girdi}/yukleme_tarihleri.csv"
    kimlikler = ["-002, örnek", "003 belge"]
    pdfler = [f"{kimlik}.PDF" for kimlik in kimlikler]
    (tmp_path / girdi).mkdir(parents=True)
    for ad in pdfler:
        (tmp_path / girdi / ad).touch()
    with (tmp_path / tarih_csv).open("w", encoding="utf-8", newline="") as dosya:
        yazici = csv.writer(dosya)
        yazici.writerow(("belge", "tarih"))
        yazici.writerows((ad, "2026-07-10") for ad in pdfler)

    sonuc = _pilotu_calistir(betik, ortam, "b", 6)

    assert sonuc.returncode == 0, sonuc.stderr
    assert _komutlar(gunluk) == [
        *_ARAC_KONTROLLERI,
        [
            "uv", "run", "staj-denetim", "sablon", *(f"--belge={ad}" for ad in pdfler),
            "--cikti", cikti,
        ],
        [
            "uv", "run", "staj-denetim", "denetle", girdi, "--alan-kaynagi", "model",
            "--yukleme-tarihleri", tarih_csv, "--cikti", cikti,
        ],
        [
            "uv", "run", "staj-denetim", "degerlendir", "--uye1", f"{cikti}/uye1.csv",
            "--uye2", f"{cikti}/uye2.csv", "--sonuclar", f"{cikti}/sonuclar.csv", "--cikti", cikti,
        ],
    ]
    for ad in ("uye1.csv", "uye2.csv", "sonuclar.csv"):
        with (tmp_path / cikti / ad).open(encoding="utf-8", newline="") as dosya:
            csv_kimlikleri = dict.fromkeys(satir["belge"] for satir in csv.DictReader(dosya))
            assert list(csv_kimlikleri) == kimlikler
