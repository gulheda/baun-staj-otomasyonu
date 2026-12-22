from base64 import b64encode
from collections import deque
from collections.abc import Iterable, Mapping
from logging import getLogger
from typing import Any, Protocol

import httpx

from staj_denetim.ayarlar import Ayarlar, model_adresini_dogrula

_logger = getLogger(__name__)


class ModelIstemcisi(Protocol):
    def tamamla(
        self,
        istem: str,
        goruntuler: list[bytes] | None = None,
        json_semasi: dict[str, Any] | None = None,
    ) -> str: ...


class OpenAIUyumluIstemci:
    def __init__(self, ayarlar: Ayarlar, *, transport: httpx.BaseTransport | None = None) -> None:
        model_adresini_dogrula(ayarlar.model_url)
        self._ayarlar = ayarlar
        self._transport = transport

    @property
    def model_adi(self) -> str:
        return self._ayarlar.model_adi

    def tamamla(
        self,
        istem: str,
        goruntuler: list[bytes] | None = None,
        json_semasi: dict[str, Any] | None = None,
    ) -> str:
        adres = self._ayarlar.model_url.rstrip("/").removesuffix("/v1")
        uc_nokta = f"{adres}/v1/chat/completions"
        if model_adresini_dogrula(uc_nokta):
            _logger.warning(
                "STAJ_SENTETIK_MOD=1 etkin. Model çağrısında yalnızca sentetik veri kullanın."
            )

        icerik: str | list[dict[str, Any]] = istem
        if goruntuler:
            icerik = [{"type": "text", "text": istem}]
            icerik.extend(
                {"type": "image_url", "image_url": {"url": _goruntu_url(goruntu)}}
                for goruntu in goruntuler
            )

        govde: dict[str, Any] = {
            "model": self._ayarlar.model_adi,
            "messages": [{"role": "user", "content": icerik}],
        }
        if json_semasi is not None:
            govde["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "yanit", "schema": json_semasi},
            }

        with httpx.Client(
            timeout=self._ayarlar.zaman_asimi, transport=self._transport, trust_env=False
        ) as istemci:
            yanit = istemci.post(uc_nokta, json=govde)
            yanit.raise_for_status()

        icerik_yaniti = yanit.json()["choices"][0]["message"]["content"]
        if not isinstance(icerik_yaniti, str):
            raise ValueError("Model yanıtının içeriği metin olmalıdır.")
        return icerik_yaniti


class SahteIstemci:
    def __init__(self, yanitlar: Mapping[str, str] | Iterable[str]) -> None:
        self._yanitlar = dict(yanitlar) if isinstance(yanitlar, Mapping) else deque(yanitlar)

    def tamamla(
        self,
        istem: str,
        goruntuler: list[bytes] | None = None,
        json_semasi: dict[str, Any] | None = None,
    ) -> str:
        if isinstance(self._yanitlar, dict):
            return self._yanitlar[istem]
        return self._yanitlar.popleft()


def _goruntu_url(goruntu: bytes) -> str:
    """Bilinen başlıkları tanır, diğer görüntüler için PNG kullanır."""
    bicim = "png"
    if goruntu.startswith(b"\xff\xd8\xff"):
        bicim = "jpeg"
    elif goruntu.startswith((b"GIF87a", b"GIF89a")):
        bicim = "gif"
    elif goruntu.startswith(b"RIFF") and goruntu[8:12] == b"WEBP":
        bicim = "webp"

    return f"data:image/{bicim};base64,{b64encode(goruntu).decode('ascii')}"
