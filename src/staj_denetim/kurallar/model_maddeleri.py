import re
from importlib.resources import files
from unicodedata import normalize

import yaml

from staj_denetim.alanlar import BaslikKutusu
from staj_denetim.dogrulayicilar import bos_mu
from staj_denetim.kurallar.temel import sonuc
from staj_denetim.sonuc import Karar, KuralSonucu

_VERI = files("staj_denetim").joinpath("veri")
_TURKCE = str.maketrans("ıçğöşü", "icgosu")


def _normallestir(metin: str) -> str:
    metin = normalize("NFC", metin).replace("İ", "i").casefold().translate(_TURKCE)
    return " ".join(metin.split())


def _kabul_alanlarini_yukle() -> set[str]:
    with _VERI.joinpath("kabul_muhendislik_alanlari.yaml").open(encoding="utf-8") as dosya:
        alanlar = yaml.safe_load(dosya)
    return {
        _normallestir(ad)
        for alan, es_anlamlilar in alanlar.items()
        for ad in (alan, *es_anlamlilar)
    }


def _surumleri_yukle() -> dict[str, dict[str, str]]:
    with _VERI.joinpath("ek1_kurallar.yaml").open(encoding="utf-8") as dosya:
        kurallar = yaml.safe_load(dosya)["kurallar"]
    tablo = next(kural["tablo"] for kural in kurallar if kural["madde"] == 25)
    return {
        surum: {satir[0]: satir[i] for satir in tablo["satirlar"]}
        for i, surum in enumerate(tablo["sutunlar"][1:], start=1)
    }


_KABUL_ALANLARI = _kabul_alanlarini_yukle()
_SURUMLER = _surumleri_yukle()
# Fakültenin boş dönem içi formunun (EK-1A) başlık kutusu; sistem EK-1A'yı bununla üretir.
# K-33: KDYS.FR.0398 kullanılır; denetim eski 0297 yazımını da kabul eder.
EK1A_BASLIK_KUTUSU = BaslikKutusu(
    dokuman_no="KDYS.FR.0398",
    ilk_yayin_tarihi="10.11.2025",
    revizyon_tarihi="",
    revizyon_no="00",
    sayfa_no="1/1",
)
_DONEM_SURUMLERI = {
    "EK-1A": dict(
        zip(
            ("Doküman No", "İlk Yayın Tarihi", "Revizyon Tarihi", "Revizyon No", "Sayfa No"),
            (v or "boş" for v in EK1A_BASLIK_KUTUSU.model_dump().values()),
            strict=True,
        )
    )
}
_DONEM_SURUMLERI["EK-1A (eski numara)"] = _DONEM_SURUMLERI["EK-1A"] | {
    "Doküman No": "KDYS.FR.0297"
}


def madde_0(
    sag_ust_ibare: str | None, baslik_metni: str | None, donem_staji: bool = False
) -> KuralSonucu:
    kanit = {"sag_ust_ibare": sag_ust_ibare, "baslik_metni": baslik_metni}
    if sag_ust_ibare is None or baslik_metni is None:
        return sonuc(0, Karar.BELIRSIZ, "Sağ üst ibare veya form başlığı okunamadı.", kanit)

    ibare = _normallestir(sag_ust_ibare)
    ibare = re.sub(r"\s*[-‐‑‒–—―−]\s*", "-", ibare).replace("ek 1", "ek-1")
    ek1 = ibare == "ek-1"
    baslik = _normallestir(baslik_metni)
    metin = f"{ibare}\n{baslik}"
    if donem_staji:
        # Fakültenin kendi formunda sağ üst ibare yok; başlık "DÖNEM İÇİ ZORUNLU STAJ KABUL FORMU".
        if (
            ibare in ("ek-1a", "")
            and "zorunlu staj kabul formu" in baslik
            and re.search(r"\bdonem ici\b", baslik)
            and not re.search(r"\byaz staji\b", metin)
        ):
            gerekce = "Belge EK-1A: başlıkta dönem içi zorunlu staj kabul formu var."
            return sonuc(0, Karar.DOGRU, gerekce, kanit)
        gerekce = (
            f"Dönem stajı başvurusunda EK-1A (Dönem İçi) formu beklenir; belgede "
            f"{sag_ust_ibare or 'ibare yok'}, {baslik_metni} var."
        )
        return sonuc(0, Karar.YANLIS, gerekce, kanit)
    if re.search(r"\b(ek-1a|donem ici)\b", metin):
        if ek1 or re.search(r"\bek-1\b", baslik) or re.search(r"\byaz staji\b", metin):
            gerekce = f"Belge türü ibareleri çelişiyor ({sag_ust_ibare}, {baslik_metni})."
            return sonuc(0, Karar.YANLIS, gerekce, kanit)
        return sonuc(0, Karar.KAPSAM_DISI, "Belgede EK-1A veya Dönem İçi yazıyor.", kanit)
    if ek1 and "zorunlu staj kabul formu (yaz staji)" in baslik:
        return sonuc(0, Karar.DOGRU, "Sağ üstte EK-1 ve başlıkta yaz stajı formu var.", kanit)
    gerekce = "Sağ üstte EK-1 ve başlıkta ZORUNLU STAJ KABUL FORMU (Yaz stajı) birlikte bulunamadı."
    return sonuc(0, Karar.YANLIS, gerekce, kanit)


def madde_9(calisan_sayisi: str | None, calisan_sayisi_deger: int | None) -> KuralSonucu:
    kanit = {"calisan_sayisi": calisan_sayisi, "calisan_sayisi_deger": calisan_sayisi_deger}
    if calisan_sayisi is None:
        return sonuc(9, Karar.BELIRSIZ, "Çalışan sayısı okunamadı.", kanit)
    if bos_mu(calisan_sayisi):
        return sonuc(9, Karar.YANLIS, "Çalışan sayısı alanı boş.", kanit)
    if calisan_sayisi_deger is None:
        return sonuc(9, Karar.YANLIS, f"{calisan_sayisi!r} bir sayı belirtmiyor.", kanit)
    if calisan_sayisi_deger <= 0:
        gerekce = f"Çalışan sayısı {calisan_sayisi_deger}, sıfırdan büyük olmalıdır."
        return sonuc(9, Karar.YANLIS, gerekce, kanit)
    return sonuc(9, Karar.DOGRU, f"Çalışan sayısı {calisan_sayisi_deger}, sıfırdan büyük.", kanit)


def madde_10(
    muhendis_sayisi_alani: str | None,
    muhendis_sayisi_deger: int | None,
    muhendis_alanlari: list[str],
) -> KuralSonucu:
    kanit = {
        "muhendis_sayisi_alani": muhendis_sayisi_alani,
        "muhendis_sayisi_deger": muhendis_sayisi_deger,
        "muhendis_alanlari": muhendis_alanlari,
    }
    if muhendis_sayisi_alani is None:
        return sonuc(10, Karar.BELIRSIZ, "Mühendis sayısı ve alanları okunamadı.", kanit)
    if bos_mu(muhendis_sayisi_alani):
        return sonuc(10, Karar.YANLIS, "Mühendis sayısı alanı boş.", kanit)
    if muhendis_sayisi_deger is None or muhendis_sayisi_deger <= 0:
        gerekce = f"{muhendis_sayisi_alani!r} sıfırdan büyük bir mühendis sayısı belirtmiyor."
        return sonuc(10, Karar.YANLIS, gerekce, kanit)
    alanlar = [alan for alan in muhendis_alanlari if not bos_mu(alan)]
    if not alanlar:
        return sonuc(10, Karar.YANLIS, "Mühendislik alanı belirtilmemiş.", kanit)
    for alan in alanlar:
        if _normallestir(alan) in _KABUL_ALANLARI:
            gerekce = f"Mühendis sayısı {muhendis_sayisi_deger}, {alan!r} kabul listesinde."
            return sonuc(10, Karar.DOGRU, gerekce, kanit)
    # K-39: bu alanda çalışan başka daldan sorumlu mühendis de kabul; bunu komisyon görür.
    gerekce = (
        f"Belirtilen alanlar ({', '.join(alanlar)}) bilgisayar/yazılım değil. "
        "Sorumlu mühendis bu alanda çalışıyorsa kabul edilir; komisyon bakar."
    )
    return sonuc(10, Karar.BELIRSIZ, gerekce, kanit)


def madde_25(baslik_kutusu: BaslikKutusu, donem_staji: bool = False) -> KuralSonucu:
    kanit = baslik_kutusu.model_dump()
    alanlar = {
        "Doküman No": baslik_kutusu.dokuman_no,
        "İlk Yayın Tarihi": baslik_kutusu.ilk_yayin_tarihi,
        "Revizyon Tarihi": baslik_kutusu.revizyon_tarihi,
        "Revizyon No": baslik_kutusu.revizyon_no,
        "Sayfa No": baslik_kutusu.sayfa_no,
    }
    okunamayan = [ad for ad, deger in alanlar.items() if deger is None]

    uyusmazliklar = []
    for surum, beklenen in (_DONEM_SURUMLERI if donem_staji else _SURUMLER).items():
        farklar = []
        for ad, deger in alanlar.items():
            if deger is None:
                continue
            hedef = beklenen[ad]
            uyuyor = bos_mu(deger) if hedef == "boş" else deger == hedef
            if not uyuyor:
                farklar.append(f"{ad} {deger!r} (beklenen {hedef})")
        if not farklar:
            if okunamayan:
                return sonuc(25, Karar.BELIRSIZ, f"{', '.join(okunamayan)} okunamadı.", kanit)
            return sonuc(25, Karar.DOGRU, f"{surum} ile beş alan da eşleşiyor.", kanit)
        uyusmazliklar.append(f"{surum} ile şu alanlar uyuşmuyor ({', '.join(farklar)}).")
    return sonuc(25, Karar.YANLIS, " ".join(uyusmazliklar), kanit)
