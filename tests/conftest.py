import pytest

from staj_denetim.sonuc import Karar, KararTuru, KuralSonucu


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
