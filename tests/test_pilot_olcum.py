import csv
import json
import os
import subprocess
from pathlib import Path

import pytest

from staj_denetim.cli import main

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
