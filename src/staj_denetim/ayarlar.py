from ipaddress import ip_address, ip_network
from os import environ
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, Field, field_validator, model_validator

_IZINLI_AGLAR = tuple(
    ip_network(ag)
    for ag in ("127.0.0.0/8", "::1/128", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)


class GuvenlikHatasi(Exception):
    """Bir adres veya dosya yolu güvenlik koşullarını karşılamadığında oluşur."""


def sentetik_yollari_dogrula(*yollar: Path | None) -> None:
    """Sentetik modda gerçek veri yollarını ve bu yollara giden bağları reddeder."""
    if environ.get("STAJ_SENTETIK_MOD") != "1":
        return
    for yol in yollar:
        if yol is not None and ("gercek" in yol.parts or "gercek" in yol.resolve().parts):
            raise GuvenlikHatasi(
                f"Sentetik modda gercek klasöründeki girdilere izin verilmiyor ({yol})."
            )


def model_adresini_dogrula(adres: str, *, sentetik_moda_izin_ver: bool = True) -> bool:
    """Model adresini doğrular ve sentetik modun etkin olup olmadığını döndürür."""
    try:
        url = httpx.URL(adres)
        host = url.host
    except (httpx.InvalidURL, UnicodeError) as hata:
        raise GuvenlikHatasi("Model adresi geçerli bir HTTP veya HTTPS adresi olmalıdır.") from hata
    if url.scheme not in {"http", "https"} or not host:
        raise GuvenlikHatasi("Model adresi geçerli bir HTTP veya HTTPS adresi olmalıdır.")

    sentetik_mod = environ.get("STAJ_SENTETIK_MOD") == "1"
    if (sentetik_mod and sentetik_moda_izin_ver) or _izinli_host(host):
        return sentetik_mod
    raise GuvenlikHatasi(f"Model sunucusuna izin verilmiyor ({host}).")


def _izinli_host(host: str) -> bool:
    try:
        ip = ip_address(host)
    except ValueError:
        izinli_hostlar = environ.get("STAJ_IZINLI_HOSTLAR", "").split(",")
        return (
            host == "localhost"
            or host.endswith(".local")
            or any(host == izinli.strip().lower() for izinli in izinli_hostlar)
        )
    return any(ip in ag for ag in _IZINLI_AGLAR)


class Ayarlar(BaseModel):
    model_url: str = Field(default="http://localhost:8000", validate_default=True)
    model_adi: str = Field(min_length=1)
    zaman_asimi: float = Field(gt=0, allow_inf_nan=False)

    @model_validator(mode="before")
    @classmethod
    def ortamdan_oku(cls, degerler: Any) -> Any:
        if not isinstance(degerler, dict):
            return degerler

        ortam_adlari = {
            "model_url": "STAJ_MODEL_URL",
            "model_adi": "STAJ_MODEL_ADI",
            "zaman_asimi": "STAJ_ZAMAN_ASIMI",
        }
        ortam_degerleri = {
            alan: environ[ortam_adi]
            for alan, ortam_adi in ortam_adlari.items()
            if ortam_adi in environ
        }
        return ortam_degerleri | degerler

    @field_validator("model_url")
    @classmethod
    def adresi_dogrula(cls, adres: str) -> str:
        model_adresini_dogrula(adres)
        return adres
