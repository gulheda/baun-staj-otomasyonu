from os import environ
from typing import Any

from pydantic import BaseModel, Field, model_validator


class Ayarlar(BaseModel):
    model_url: str = "http://localhost:8000"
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
