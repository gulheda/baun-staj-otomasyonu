from datetime import date

import holidays
import pytest

from staj_denetim import takvim
from staj_denetim.takvim import donem_staj_penceresi, is_gunleri, resmi_tatiller, staj_penceresi


@pytest.mark.parametrize(
    ("yil", "ilk", "son"),
    [
        (2023, date(2023, 7, 8), date(2023, 10, 1)),
        (2024, date(2024, 6, 15), date(2024, 9, 8)),
        (2025, date(2025, 6, 21), date(2025, 9, 21)),
        (2026, date(2026, 7, 15), date(2026, 9, 13)),
        (2027, date(2027, 7, 3), None),
    ],
)
def test_staj_penceresi(yil: int, ilk: date, son: date | None) -> None:
    assert staj_penceresi(yil) == (ilk, son)


@pytest.mark.parametrize(
    ("gun", "ilk", "son"),
    [
        (date(2023, 10, 2), date(2023, 10, 2), date(2024, 6, 4)),
        (date(2026, 3, 2), date(2025, 9, 22), date(2026, 6, 30)),
        (date(2026, 8, 3), date(2025, 9, 22), date(2026, 6, 30)),
        (date(2026, 11, 2), date(2026, 9, 14), date(2027, 6, 18)),
    ],
)
def test_donem_staj_penceresi(gun: date, ilk: date, son: date) -> None:
    assert donem_staj_penceresi(gun) == (ilk, son)


@pytest.mark.parametrize("gun", [date(2022, 10, 3), date(2027, 9, 20)])
def test_donem_staj_penceresi_takvim_eksik(gun: date) -> None:
    with pytest.raises(KeyError):
        donem_staj_penceresi(gun)


def test_iki_uc_dahil_hafta_sonu() -> None:
    cuma, cumartesi, pazartesi = date(2026, 8, 7), date(2026, 8, 8), date(2026, 8, 10)
    assert is_gunleri(cuma, pazartesi, False) == [cuma, pazartesi]
    assert is_gunleri(cuma, pazartesi, True) == [cuma, cumartesi, pazartesi]
    assert is_gunleri(cuma, cuma, False) == [cuma]


def test_yil_degisiminde_tatil() -> None:
    ilk, son = date(2025, 12, 31), date(2026, 1, 2)
    assert is_gunleri(ilk, son, False) == [ilk, son]


def test_tam_gun_tatiller_her_iki_ayarda_da_haric() -> None:
    tatiller = resmi_tatiller(2026)
    assert "Demokrasi" in tatiller[date(2026, 7, 15)]
    assert "Zafer" in tatiller[date(2026, 8, 30)]
    for gun in (date(2026, 7, 15), date(2026, 5, 30), date(2026, 10, 29)):
        assert is_gunleri(gun, gun, True) == []
        assert is_gunleri(gun, gun, True, yarim_gun_sayilir=True) == []


@pytest.mark.parametrize("gun", [date(2026, 3, 19), date(2026, 5, 26), date(2026, 10, 28)])
def test_yarim_gun_tam_is_gunu_sayilir(gun: date) -> None:
    # K-38: arife ve 28 Ekim tam iş günü; eski ayar (False) yine ayrı tutulabilir.
    assert gun not in resmi_tatiller(gun.year)
    assert is_gunleri(gun, gun, False) == [gun]
    assert is_gunleri(gun, gun, False, yarim_gun_sayilir=False) == []


def test_28_ekim_iceren_hafta_tam_sayilir() -> None:
    # 26–30.10.2026: 28 Ekim (yarım gün) sayılır, 29 Ekim bayram sayılmaz.
    gunler = is_gunleri(date(2026, 10, 26), date(2026, 10, 30), False)
    assert gunler == [date(2026, 10, d) for d in (26, 27, 28, 30)]


def test_yarim_gun_kategorisi_eksikse_arife_bayramdan_turetilir(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Takvim(dict[date, str]):
        supported_categories = (holidays.PUBLIC,)

    arife, bayram = date(2031, 6, 4), date(2031, 6, 5)
    monkeypatch.setattr(takvim, "_tatiller", takvim._tatiller.__wrapped__)
    monkeypatch.setattr(holidays, "TR", lambda **kwargs: Takvim({bayram: "Kurban Bayramı"}))
    assert is_gunleri(arife, bayram, True, yarim_gun_sayilir=False) == []
    assert is_gunleri(arife, bayram, True) == [arife]


def test_secili_hafta_gunleri_sayilir() -> None:
    # W-21: dönem stajında yalnız işaretli günler (0=Pazartesi); pazar ve tatil sayılmaz.
    pazartesi, pazar = date(2026, 11, 2), date(2026, 11, 8)
    assert is_gunleri(pazartesi, pazar, True, staj_gunleri=(0, 2, 5)) == [
        pazartesi, date(2026, 11, 4), date(2026, 11, 7),
    ]
    # İşaretli cumartesi, "cumartesi çalışılıyor" beyanı (True) olmadan sayılmaz.
    assert is_gunleri(pazartesi, pazar, False, staj_gunleri=(0, 2, 5)) == [
        pazartesi, date(2026, 11, 4),
    ]
    assert is_gunleri(date(2027, 1, 1), date(2027, 1, 1), False, staj_gunleri=(4,)) == []
