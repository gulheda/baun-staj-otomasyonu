import json
from base64 import b64decode

import httpx
import pytest
from pydantic import ValidationError

from staj_denetim.ayarlar import Ayarlar
from staj_denetim.model_istemcisi import ModelIstemcisi, OpenAIUyumluIstemci, SahteIstemci


@pytest.mark.usefixtures("model_ortami")
def test_ayarlar_ortami_okur_ve_yerel_adrese_varsayilir() -> None:
    ayarlar = Ayarlar()

    assert ayarlar.model_url == "http://localhost:8000"
    assert ayarlar.model_adi == "ornek-model"
    assert ayarlar.zaman_asimi == 12.5


@pytest.mark.usefixtures("model_ortami")
@pytest.mark.parametrize(
    ("degisken", "alan"),
    [("STAJ_MODEL_ADI", "model_adi"), ("STAJ_ZAMAN_ASIMI", "zaman_asimi")],
)
def test_model_adi_ve_zaman_asimi_gereklidir(
    monkeypatch: pytest.MonkeyPatch, degisken: str, alan: str
) -> None:
    monkeypatch.delenv(degisken)

    with pytest.raises(ValidationError, match=alan):
        Ayarlar()


@pytest.mark.usefixtures("model_ortami")
def test_ayarlarda_acik_degerler_ortamdan_onceliklidir() -> None:
    ayarlar = Ayarlar(model_adi="secilen-model", zaman_asimi=2.0)

    assert ayarlar.model_adi == "secilen-model"
    assert ayarlar.zaman_asimi == 2.0


@pytest.mark.usefixtures("model_ortami")
def test_openai_isteginde_goruntuler_ve_json_semasi(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STAJ_MODEL_URL", "http://localhost:8123/v1/")
    png = b"\x89PNG\r\n\x1a\n"
    jpeg = b"\xff\xd8\xff"
    gif = b"GIF89a"
    webp = b"RIFF\x00\x00\x00\x00WEBP"
    sema = {"type": "object", "properties": {"karar": {"type": "string"}}}

    def yanitla(istek: httpx.Request) -> httpx.Response:
        assert istek.method == "POST"
        assert str(istek.url) == "http://localhost:8123/v1/chat/completions"
        assert istek.extensions["timeout"] == dict.fromkeys(
            ("connect", "read", "write", "pool"), 12.5
        )
        govde = json.loads(istek.content)
        assert govde["model"] == "ornek-model"
        assert govde["response_format"] == {
            "type": "json_schema",
            "json_schema": {"name": "yanit", "schema": sema},
        }
        (mesaj,) = govde["messages"]
        assert mesaj["role"] == "user"
        metin, *goruntu_parcalari = mesaj["content"]
        assert metin == {"type": "text", "text": "Örnek istem"}
        for parca, (bicim, goruntu) in zip(
            goruntu_parcalari,
            [("png", png), ("jpeg", jpeg), ("gif", gif), ("webp", webp)],
            strict=True,
        ):
            assert parca["type"] == "image_url"
            onek, veri = parca["image_url"]["url"].split(",", maxsplit=1)
            assert onek == f"data:image/{bicim};base64"
            assert b64decode(veri, validate=True) == goruntu
        return httpx.Response(200, json={"choices": [{"message": {"content": "Örnek yanıt"}}]})

    istemci: ModelIstemcisi = OpenAIUyumluIstemci(Ayarlar(), transport=httpx.MockTransport(yanitla))

    assert istemci.tamamla("Örnek istem", [png, jpeg, gif, webp], sema) == "Örnek yanıt"


@pytest.mark.usefixtures("model_ortami")
def test_openai_duz_metin_istegi() -> None:
    def yanitla(istek: httpx.Request) -> httpx.Response:
        assert str(istek.url) == "http://localhost:8000/v1/chat/completions"
        assert json.loads(istek.content) == {
            "model": "ornek-model",
            "messages": [{"role": "user", "content": "Örnek istem"}],
        }
        return httpx.Response(200, json={"choices": [{"message": {"content": "Örnek yanıt"}}]})

    istemci = OpenAIUyumluIstemci(Ayarlar(), transport=httpx.MockTransport(yanitla))

    assert istemci.tamamla("Örnek istem") == "Örnek yanıt"


@pytest.mark.usefixtures("model_ortami")
def test_openai_http_hatasi_iletilir() -> None:
    istemci = OpenAIUyumluIstemci(
        Ayarlar(), transport=httpx.MockTransport(lambda _: httpx.Response(503))
    )

    with pytest.raises(httpx.HTTPStatusError) as hata:
        istemci.tamamla("Örnek istem")
    assert hata.value.response.status_code == 503


@pytest.mark.usefixtures("model_ortami")
def test_openai_yanit_icerigi_metin_olmalidir() -> None:
    def yanitla(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": None}}]})

    istemci = OpenAIUyumluIstemci(Ayarlar(), transport=httpx.MockTransport(yanitla))

    with pytest.raises(ValueError, match="metin"):
        istemci.tamamla("Örnek istem")


def test_sahte_istemci_isteme_gore_yanit_verir() -> None:
    istemci = SahteIstemci({"Birinci istem": "Birinci yanıt", "İkinci istem": "İkinci yanıt"})

    assert istemci.tamamla("İkinci istem") == "İkinci yanıt"
    assert istemci.tamamla("Birinci istem") == "Birinci yanıt"
    with pytest.raises(KeyError):
        istemci.tamamla("Eşleşmeyen istem")


def test_sahte_istemci_yanitlari_sirayla_verir() -> None:
    istemci = SahteIstemci(["Birinci yanıt", "İkinci yanıt"])

    assert istemci.tamamla("Örnek istem") == "Birinci yanıt"
    assert istemci.tamamla("Örnek istem") == "İkinci yanıt"
    with pytest.raises(IndexError):
        istemci.tamamla("Örnek istem")
