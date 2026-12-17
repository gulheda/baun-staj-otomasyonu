import pytest

from staj_denetim.sonuc import Karar, KararTuru, KuralSonucu


def sentetik_tc(on_ek: str = "10") -> str:
    ilk_dokuz = on_ek.ljust(9, "0")
    haneler = [int(rakam) for rakam in ilk_dokuz]
    onuncu = (7 * sum(haneler[::2]) - sum(haneler[1::2])) % 10
    on_birinci = (sum(haneler) + onuncu) % 10
    return f"{ilk_dokuz}{onuncu}{on_birinci}"


@pytest.fixture
def kural_sonucu() -> KuralSonucu:
    return KuralSonucu(
        madde=3,
        baslik="Örnek madde",
        karar=Karar.DOGRU,
        karar_turu=KararTuru.KURAL,
        gerekce="Örnek alan beklenen biçime uyuyor.",
    )


@pytest.fixture
def model_ortami(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("STAJ_MODEL_URL", raising=False)
    monkeypatch.setenv("STAJ_MODEL_ADI", "ornek-model")
    monkeypatch.setenv("STAJ_ZAMAN_ASIMI", "12.5")
