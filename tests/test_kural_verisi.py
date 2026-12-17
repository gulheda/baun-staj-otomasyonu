from importlib.resources import files
from typing import Any

import pytest
import yaml

from staj_denetim.sonuc import KararTuru

VERI = files("staj_denetim").joinpath("veri")


@pytest.fixture(scope="module")
def kurallar() -> list[dict[str, Any]]:
    with VERI.joinpath("ek1_kurallar.yaml").open(encoding="utf-8") as dosya:
        return yaml.safe_load(dosya)["kurallar"]


def test_etkin_ve_kaldirilan_maddeler(kurallar: list[dict[str, Any]]) -> None:
    assert len(kurallar) == 27
    assert {kural["madde"] for kural in kurallar if not kural.get("kaldirildi")} == {
        *range(23),
        25,
        26,
    }
    assert {kural["madde"] for kural in kurallar if kural.get("kaldirildi") is True} == {23, 24}


def test_karar_turleri(kurallar: list[dict[str, Any]]) -> None:
    assert {kural["madde"]: kural["karar_turu"] for kural in kurallar} == {
        **dict.fromkeys(range(27), KararTuru.KURAL),
        **dict.fromkeys((0, 9, 10, 25), KararTuru.MODEL),
        **dict.fromkeys((19, 20, 22), KararTuru.MODEL_PDF),
    }


def test_akademik_takvimdeki_yillar_ve_yayimlanmayan_tarihler() -> None:
    with VERI.joinpath("akademik_takvim.yaml").open(encoding="utf-8") as dosya:
        takvim = yaml.safe_load(dosya)

    yillar = takvim["egitim_yillari"]
    assert set(yillar) == {"2022-23", "2023-24", "2024-25", "2025-26", "2026-27"}
    assert yillar["2026-27"]["guz_baslangic"] is None
    assert yillar["2026-27"]["aciklama"] == "2027-28 takvimi henüz yayımlanmadı"

    pencereler = takvim["yaz_staj_penceresi"]
    assert set(pencereler) == set(range(2023, 2028))
    assert pencereler[2027]["bitis"] is None
    assert pencereler[2027]["aciklama"] == "Bitiş, 2027-28 takvimine bağlı"
