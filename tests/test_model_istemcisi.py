import json
from base64 import b64decode
from logging import WARNING

import httpx
import pytest
from pydantic import ValidationError

from staj_denetim.ayarlar import Ayarlar, GuvenlikHatasi
from staj_denetim.model_istemcisi import ModelIstemcisi, OpenAIUyumluIstemci, SahteIstemci


@pytest.fixture
def adres_ortami(model_ortami: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("STAJ_SENTETIK_MOD", raising=False)
    monkeypatch.delenv("STAJ_IZINLI_HOSTLAR", raising=False)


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


@pytest.mark.usefixtures("adres_ortami")
@pytest.mark.parametrize(
    "adres",
    [
        "http://localhost:8000",
        "http://127.10.20.30",
        "http://[::1]",
        "http://10.20.30.40",
        "http://172.31.255.255",
        "http://192.168.1.5",
        "https://model.kurum.local",
    ],
)
def test_yerel_model_adresleri_kabul_edilir(adres: str) -> None:
    ayarlar = Ayarlar(model_url=adres)
    assert ayarlar.model_url == adres
    OpenAIUyumluIstemci(ayarlar)


@pytest.mark.usefixtures("adres_ortami")
@pytest.mark.parametrize(
    "adres",
    [
        "https://api.openai.com",
        "https://localhost@api.openai.com",
        "https://model.local.example.com",
        "http://172.32.0.1",
        "http://169.254.1.1",
    ],
)
def test_izin_verilmeyen_model_adresleri_reddedilir(adres: str) -> None:
    with pytest.raises(GuvenlikHatasi, match="Model sunucusuna izin verilmiyor"):
        Ayarlar(model_url=adres)


@pytest.mark.usefixtures("adres_ortami")
def test_izin_listesindeki_model_sunucusu_kabul_edilir(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STAJ_IZINLI_HOSTLAR", " model.example.edu , DIGER.EXAMPLE.EDU ")
    monkeypatch.setenv("STAJ_MODEL_URL", "https://diger.example.edu:8443")

    OpenAIUyumluIstemci(Ayarlar())
    with pytest.raises(GuvenlikHatasi):
        Ayarlar(model_url="https://alt.diger.example.edu")


@pytest.mark.usefixtures("adres_ortami")
def test_sentetik_mod_her_model_cagrisinda_uyarir(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("STAJ_MODEL_URL", "https://api.openai.com")
    monkeypatch.setenv("STAJ_SENTETIK_MOD", "true")
    with pytest.raises(GuvenlikHatasi):
        Ayarlar()

    monkeypatch.setenv("STAJ_SENTETIK_MOD", "1")

    def yanitla(istek: httpx.Request) -> httpx.Response:
        assert istek.url == "https://api.openai.com/v1/chat/completions"
        return httpx.Response(200, json={"choices": [{"message": {"content": "Örnek yanıt"}}]})

    istemci = OpenAIUyumluIstemci(Ayarlar(), transport=httpx.MockTransport(yanitla))

    for uyari_sayisi in (1, 2):
        assert istemci.tamamla("Örnek istem") == "Örnek yanıt"
        assert len(caplog.records) == uyari_sayisi
        assert caplog.records[-1].levelno == WARNING
        assert "STAJ_SENTETIK_MOD=1" in caplog.records[-1].message


@pytest.mark.usefixtures("adres_ortami")
def test_ayarlar_degisirse_izinsiz_model_istegi_gonderilmez() -> None:
    def yanitla(_: httpx.Request) -> httpx.Response:
        pytest.fail("İzin verilmeyen sunucuya istek gönderildi.")

    ayarlar = Ayarlar()
    transport = httpx.MockTransport(yanitla)
    istemci = OpenAIUyumluIstemci(ayarlar, transport=transport)
    ayarlar.model_url = "https://api.openai.com"

    with pytest.raises(GuvenlikHatasi):
        OpenAIUyumluIstemci(ayarlar, transport=transport)
    with pytest.raises(GuvenlikHatasi):
        istemci.tamamla("Örnek istem", [b"sentetik-goruntu"])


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
