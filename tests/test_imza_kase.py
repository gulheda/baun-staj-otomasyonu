import json
from unittest.mock import Mock

import pytest

from staj_denetim.imza_kase import ImzaKaseOkumasi, imza_kase_degerlendir
from staj_denetim.model_istemcisi import SahteIstemci

_KUTU = {
    "var": True,
    "islak": True,
    "yapistirilmis_gorunum": False,
    "gerekce": "Mürekkep kalınlığı değişiyor.",
}
_YANIT = {
    "yetkili_kase": _KUTU,
    "yetkili_imza": dict(_KUTU, islak=None, gerekce="Kalem izi seçilemiyor."),
    "ogrenci_imza": {
        "var": False,
        "islak": None,
        "yapistirilmis_gorunum": None,
        "gerekce": "Kutu boş.",
    },
}
_PNG = b"sentetik-sayfa"


def test_model_istemi_goruntuyu_semayi_ve_olcutleri_icerir() -> None:
    istemci = Mock(wraps=SahteIstemci([json.dumps(_YANIT)]))
    okuma = imza_kase_degerlendir(istemci, _PNG)
    assert okuma.model_dump() == _YANIT
    istemci.tamamla.assert_called_once()
    cagri = istemci.tamamla.call_args
    assert cagri.kwargs["goruntuler"] == [_PNG]
    assert cagri.kwargs["json_semasi"] == ImzaKaseOkumasi.model_json_schema()
    (istem,) = cagri.args
    for ifade in (
        "altındaki matbu yazı ve çizgilerle üst üste biner",
        "düz renkli dikdörtgen bir zemin",
        "Kenarları keskin değildir",
        "çözünürlüğü belgenin geri kalanıyla aynıdır",
        "Tahmin etme",
        "null",
    ):
        assert ifade in istem


@pytest.mark.parametrize(
    "bozuk",
    [
        "geçersiz JSON",
        "{}",
        json.dumps(dict(_YANIT, yetkili_kase=dict(_KUTU, var="true"))),
        json.dumps(dict(_YANIT, ogrenci_imza=dict(_KUTU, gerekce="  "))),
    ],
)
def test_bozuk_yanit_tekrar_denenir(bozuk: str) -> None:
    istemci = SahteIstemci([bozuk, json.dumps(_YANIT)])
    assert imza_kase_degerlendir(istemci, _PNG).model_dump() == _YANIT


def test_iki_bozuk_yanit_belirsiz_ve_hata_kaydi(caplog: pytest.LogCaptureFixture) -> None:
    istemci = Mock(wraps=SahteIstemci(["bozuk-icerik", "{}"]))
    okuma = imza_kase_degerlendir(istemci, _PNG)
    assert istemci.tamamla.call_count == 2
    (kayit,) = caplog.records
    assert kayit.levelname == "ERROR"
    assert "bozuk-icerik" not in caplog.text
    for kutu in (okuma.yetkili_kase, okuma.yetkili_imza, okuma.ogrenci_imza):
        assert kutu.var is kutu.islak is kutu.yapistirilmis_gorunum is None
        assert kutu.gerekce == kayit.message
