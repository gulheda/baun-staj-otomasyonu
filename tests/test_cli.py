import csv
import json
from datetime import date
from pathlib import Path
from shutil import copyfile
from typing import Any
from unittest.mock import Mock

import httpx
import pytest
from test_pdf_yapisi import _pdf

from staj_denetim import cli
from staj_denetim.sentetik import uret
from staj_denetim.sentetik.varyantlar import varyantlar
from staj_denetim.sonuc import BelgeDenetimSonucu


def _etiket(yol: Path) -> dict[str, Any]:
    return json.loads(yol.with_suffix(".etiket.json").read_bytes())


def _json_sonucu(yol: Path) -> BelgeDenetimSonucu:
    return BelgeDenetimSonucu.model_validate_json(yol.read_bytes())


def test_model_kipi_csv_json_ve_ozet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    girdiler = tmp_path / "pdf"
    girdiler.mkdir()
    cikti = tmp_path / "cikti"
    tarihler = tmp_path / "tarihler.csv"
    tarihler.write_text("belge,tarih\n001.pdf,2026-07-10\n002,2026-07-10\n", encoding="utf-8")
    yollar = uret(2, 1, tmp_path / "etiketler")
    yanitlar = []
    for yol in yollar:
        (girdiler / yol.with_suffix(".pdf").name).write_bytes(_pdf())
        etiket = _etiket(yol)
        for anahtar in ("alanlar", "imza_kase"):
            yanitlar.append(json.dumps(etiket[anahtar], ensure_ascii=False))
    siradaki_yanit = iter(yanitlar)

    def yanitla(istek: httpx.Request) -> httpx.Response:
        assert str(istek.url) == "http://localhost:8123/v1/chat/completions"
        govde = json.loads(istek.content)
        assert govde["model"] == "ornek-model"
        assert govde["messages"][0]["content"][1]["image_url"]["url"].startswith(
            "data:image/png;base64,"
        )
        return httpx.Response(
            200, json={"choices": [{"message": {"content": next(siradaki_yanit)}}]}
        )

    asil_istemci = cli.OpenAIUyumluIstemci
    monkeypatch.setattr(
        cli,
        "OpenAIUyumluIstemci",
        lambda ayarlar: asil_istemci(ayarlar, transport=httpx.MockTransport(yanitla)),
    )
    monkeypatch.setenv("STAJ_MODEL_URL", "http://localhost:8123")
    monkeypatch.setenv("STAJ_MODEL_ADI", "ornek-model")
    monkeypatch.setenv("STAJ_ZAMAN_ASIMI", "12.5")
    cli.main(
        [
            "denetle",
            str(girdiler),
            "--yukleme-tarihleri",
            str(tarihler),
            "--cikti",
            str(cikti),
            "--bugun",
            "2026-12-22",
        ]
    )

    with (cikti / "sonuclar.csv").open(encoding="utf-8", newline="") as dosya:
        okuyucu = csv.DictReader(dosya)
        assert okuyucu.fieldnames == ["belge", "madde", "baslik", "karar", "karar_turu", "gerekce"]
        satirlar = list(okuyucu)
    assert len(satirlar) == 2 * 25
    assert {yol.name for yol in cikti.iterdir()} == {"sonuclar.csv", "001.json", "002.json"}
    for i, kimlik in enumerate(("001", "002")):
        belge = _json_sonucu(cikti / f"{kimlik}.json")
        assert belge.iz.model_adi == "ornek-model"
        assert belge.iz.ham_yanitlar == dict(
            zip(("alanlar", "imza_kase"), yanitlar[i * 2 : i * 2 + 2], strict=True)
        )
        assert [(s["madde"], s["karar"]) for s in satirlar if s["belge"] == kimlik] == [
            (str(s.madde), s.karar) for s in belge.sonuclar
        ]
    ozet = capsys.readouterr().out
    assert "001: DOGRU=25, YANLIS=0, BELIRSIZ=0" in ozet
    assert "002: DOGRU=24, YANLIS=1, BELIRSIZ=0" in ozet


def test_etiket_kipi_tum_g07_varyantlarini_yalniz_jsonla_denetler(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    girdiler = tmp_path / "yalniz-etiket"
    girdiler.mkdir()
    cikti = tmp_path / "cikti"
    yollar = uret(len(varyantlar), 1, tmp_path / "uretim")
    for yol in yollar:
        kaynak = yol.with_suffix(".etiket.json")
        copyfile(kaynak, girdiler / kaynak.name)
    istemci = Mock(side_effect=AssertionError("Model kipine girildi."))
    monkeypatch.setattr(cli, "OpenAIUyumluIstemci", istemci)
    cli.main(
        [
            "denetle",
            str(girdiler),
            "--cikti",
            str(cikti),
            "--bugun",
            "2026-12-22",
            "--alan-kaynagi",
            "etiket",
        ]
    )

    istemci.assert_not_called()
    for yol in yollar:
        etiket = _etiket(yol)
        belge = _json_sonucu(cikti / f"{yol.stem}.json")
        assert {str(s.madde): s.karar for s in belge.sonuclar} == etiket["beklenen"], yol.name
        assert belge.iz.model_adi is None and not belge.iz.ham_yanitlar
    yapistirma = _json_sonucu(cikti / "019.json")
    assert yapistirma.madde(19).kanit["okuma"]["yapistirilmis_gorunum"] is True
    assert yapistirma.madde(20).kanit["okuma"]["yapistirilmis_gorunum"] is False


def test_etiket_kipi_kural_kararini_yeniden_hesaplar(tmp_path: Path) -> None:
    (yol,) = uret(1, 1, tmp_path)
    etiket = _etiket(yol)
    etiket["beklenen"].update({"4": "YANLIS", "25": "YANLIS"})
    yol.with_suffix(".etiket.json").write_text(json.dumps(etiket), encoding="utf-8")
    tarihler = tmp_path / "tarihler.csv"
    tarihler.write_text("belge,tarih\n001,2026-07-20\n", encoding="utf-8")
    cikti = tmp_path / "cikti"
    cli.main(
        [
            "denetle",
            str(yol),
            "--cikti",
            str(cikti),
            "--alan-kaynagi",
            "etiket",
            "--bugun",
            "2026-12-22",
            "--yukleme-tarihleri",
            str(tarihler),
        ]
    )
    belge = _json_sonucu(cikti / "001.json")
    assert belge.madde(4).karar == "DOGRU"
    assert belge.madde(25).karar == "YANLIS"
    assert belge.madde(21).karar == "YANLIS"


def test_model_kipi_dis_adres_korumasini_kullanir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = tmp_path / "001.pdf"
    pdf.touch()
    cikti = tmp_path / "cikti"
    tarihler = tmp_path / "tarihler.csv"
    tarihler.write_text("belge,tarih\n001,2026-07-10\n", encoding="utf-8")
    monkeypatch.delenv("STAJ_SENTETIK_MOD", raising=False)
    monkeypatch.delenv("STAJ_IZINLI_HOSTLAR", raising=False)
    monkeypatch.setenv("STAJ_MODEL_URL", "https://model.example.test")
    monkeypatch.setenv("STAJ_MODEL_ADI", "ornek-model")
    monkeypatch.setenv("STAJ_ZAMAN_ASIMI", "12.5")
    istek = Mock()
    monkeypatch.setattr(httpx.Client, "post", istek)
    with pytest.raises(SystemExit) as hata:
        cli.main(
            [
                "denetle",
                str(pdf),
                "--yukleme-tarihleri",
                str(tarihler),
                "--cikti",
                str(cikti),
            ]
        )
    assert hata.value.code == 2
    assert "Model sunucusuna izin verilmiyor" in capsys.readouterr().err
    istek.assert_not_called()
    assert not cikti.exists()


@pytest.mark.parametrize("girdi_turu", ["dogrudan", "sembolik_bag", "tarih_csv"])
def test_sentetik_mod_gercek_klasorundeki_girdiyi_reddeder(
    girdi_turu: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    gercek = tmp_path / "gercek"
    gercek.mkdir()
    pdf = (tmp_path if girdi_turu == "tarih_csv" else gercek) / "x.pdf"
    pdf.write_bytes(_pdf())
    girdi = pdf
    if girdi_turu == "sembolik_bag":
        girdi = tmp_path / "sentetik"
        girdi.mkdir()
        (girdi / pdf.name).symlink_to(pdf)
    tarihler = (gercek if girdi_turu == "tarih_csv" else tmp_path) / "tarihler.csv"
    tarihler.write_text("belge,tarih\nx,2026-07-10\n", encoding="utf-8")
    cikti = tmp_path / "cikti"
    monkeypatch.setenv("STAJ_SENTETIK_MOD", "1")
    monkeypatch.setenv("STAJ_MODEL_URL", "https://model.example.test")
    monkeypatch.setenv("STAJ_MODEL_ADI", "ornek-model")
    monkeypatch.setenv("STAJ_ZAMAN_ASIMI", "12.5")
    istemci = Mock(side_effect=AssertionError("Model istemcisi kuruldu."))
    monkeypatch.setattr(cli, "OpenAIUyumluIstemci", istemci)

    with pytest.raises(SystemExit) as hata:
        cli.main(
            ["denetle", str(girdi), "--yukleme-tarihleri", str(tarihler), "--cikti", str(cikti)]
        )

    assert hata.value.code == 2
    assert "Sentetik modda gercek klasöründeki girdilere izin verilmiyor" in capsys.readouterr().err
    istemci.assert_not_called()
    assert not cikti.exists()


@pytest.mark.parametrize(("cikti_adi", "sembolik_bag"), [("sonuclar.csv", False), ("x.json", True)])
def test_yukleme_tarihleriyle_ayni_yola_cozulen_cikti_reddedilir(
    cikti_adi: str,
    sembolik_bag: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(_pdf())
    cikti = tmp_path / "cikti"
    cikti.mkdir()
    cakisan_yol = cikti / cikti_adi
    icerik = "belge,tarih\nx,2026-07-10\n"
    cakisan_yol.write_text(icerik, encoding="utf-8")
    tarihler = cakisan_yol
    if sembolik_bag:
        tarihler = tmp_path / "tarihler.csv"
        tarihler.symlink_to(cakisan_yol)
    denetim = Mock(side_effect=AssertionError("Denetim başlatıldı."))
    monkeypatch.setattr(cli, "_modellerle_denetle", denetim)

    with pytest.raises(SystemExit) as hata:
        cli.main(["denetle", str(pdf), "--yukleme-tarihleri", str(tarihler), "--cikti", str(cikti)])

    assert hata.value.code == 2
    assert "Yükleme tarihleri dosyası çıktı dosyasıyla çakışıyor" in capsys.readouterr().err
    denetim.assert_not_called()
    assert {yol.name for yol in cikti.iterdir()} == {cikti_adi}
    assert cakisan_yol.read_text(encoding="utf-8") == icerik


def test_model_kipi_etiketteki_donem_stajini_iletir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "001.pdf").write_bytes(b"%PDF-")
    (tmp_path / "001.etiket.json").write_text('{"donem_staji": true}', encoding="utf-8")
    (tmp_path / "002.pdf").write_bytes(b"%PDF-")
    yakala = Mock(return_value=[])
    monkeypatch.setattr(cli, "toplu_denetle", yakala)
    monkeypatch.setattr(cli, "OpenAIUyumluIstemci", Mock())
    monkeypatch.setattr(cli, "Ayarlar", Mock())
    tarih = date(2026, 7, 1)
    cli._modellerle_denetle(
        [tmp_path / "001.pdf", tmp_path / "002.pdf"], {"001": tarih, "002": tarih}, tarih
    )
    assert [g.donem_staji for g in yakala.call_args.args[0]] == [True, False]
