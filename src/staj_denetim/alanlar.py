from typing import Any

from pydantic import BaseModel, ConfigDict

from staj_denetim.kurallar.kase import KaseOkumasi


class BaslikKutusu(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    dokuman_no: str | None
    ilk_yayin_tarihi: str | None
    revizyon_tarihi: str | None
    revizyon_no: str | None
    sayfa_no: str | None


class Ek1Alanlari(BaseModel):
    """Metin alanlarında None okunamayan, boş dize ise boş bırakılan alanı gösterir."""

    model_config = ConfigDict(extra="forbid", strict=True)

    sag_ust_ibare: str | None
    baslik_metni: str | None

    ogrenci_no: str | None
    ad_soyad: str | None
    tc_kimlik: str | None
    uyruk: str | None
    eposta: str | None
    telefon: str | None

    firma_adi: str | None
    faaliyet_alani: str | None
    firma_telefonu: str | None
    firma_epostasi: str | None
    calisan_sayisi: str | None
    muhendis_sayisi_alani: str | None
    firma_kasesi: KaseOkumasi

    yurt_disi: str | None
    baslangic: str | None
    bitis: str | None
    cumartesi: str | None
    ucret: str | None
    gun_sayisi_alani: str | None

    yetkili_ad_soyad: str | None
    yetkili_unvan: str | None
    yetkili_eposta: str | None
    yetkili_telefon: str | None
    yetkili_kasesi: KaseOkumasi

    onay_tarihi: str | None
    baslik_kutusu: BaslikKutusu

    calisan_sayisi_deger: int | None
    muhendis_sayisi_deger: int | None
    muhendis_alanlari: list[str]


def ek1_json_semasi() -> dict[str, Any]:
    return Ek1Alanlari.model_json_schema()
