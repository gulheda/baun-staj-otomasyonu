"""Staj defteri PDF'inin otomatik ön kontrolü (W-34). Yalnız uyarır; karar komisyonundur (K-21)."""

import re
import unicodedata
from datetime import date
from typing import NamedTuple

from staj_denetim.dogrulayicilar import eh_coz
from staj_denetim.takvim import gun_dokumu, is_gunleri

from .belgeler import pdf_metinleri
from .models import Basvuru

_TARIH = re.compile(r"(?<![\d./])(\d{1,2})([./])(\d{1,2})\2(\d{4})(?!\d)")
_SABLON = re.compile(r"\[[^\]\n]*giriniz\]|\.{8,}|…{3,}", re.IGNORECASE)
_BAGLANTI = re.compile(r"https?://\S+", re.IGNORECASE)
TARANMIS = "Taranmış defter: tarih denetimi yapılamadı, sayfalara gözle bakın."


class Bulgu(NamedTuple):
    sayfa: int | None  # 1'den başlar; None: defterin geneli
    metin: str


def _sade(metin: str) -> str:
    """Büyük/küçük harf, Türkçe karakter ve boşluk farkını siler."""
    metin = unicodedata.normalize("NFKD", metin.replace("İ", "i").casefold().replace("ı", "i"))
    return " ".join("".join(c for c in metin if not unicodedata.combining(c)).split())


def _gunler(gunler: list[date]) -> str:
    return ", ".join(f"{g:%d.%m.%Y}" for g in gunler)


def defter_on_kontrol(pdf_bytes: bytes, basvuru: Basvuru) -> list[Bulgu]:
    """PDF açılamıyorsa PdfiumError yükselir; yükleme formu bunu zaten reddeder."""
    sayfalar, baglantilar = pdf_metinleri(pdf_bytes)
    bulgular = []

    ek1 = getattr(basvuru, "ek1_formu", None)
    ilk = (ek1 and ek1.baslangic) or basvuru.baslangic_tarihi
    son = (ek1 and ek1.bitis) or basvuru.bitis_tarihi
    secili = basvuru.staj_gunleri or None
    beklenen = []
    if ilk and son:
        # K-07: beklenen günlerde cumartesi sayılmaz (büro Excel'iyle aynı hesap).
        beklenen = is_gunleri(ilk, son, False, staj_gunleri=secili)
        if len(sayfalar) < len(beklenen) + 1:
            bulgular.append(Bulgu(None, (
                f"Eksik sayfa: {len(sayfalar)} sayfa var, en az {len(beklenen) + 1} olmalı "
                f"(kapak + {len(beklenen)} iş günü)."
            )))

    if not any(s.strip() for s in sayfalar):
        return [*bulgular, Bulgu(None, TARANMIS)]

    kapak = _sade(sayfalar[0])
    ad = _sade(basvuru.ogrenci.get_full_name())
    numara = basvuru.ogrenci.ogrenci_no.strip()
    if ad and ad not in kapak:
        bulgular.append(Bulgu(1, "Kapakta öğrenci adı bulunamadı."))
    if numara and not re.search(rf"(?<!\d){re.escape(numara)}(?!\d)", kapak):
        bulgular.append(Bulgu(1, "Kapakta öğrenci numarası bulunamadı."))

    # Girilen (geçerli) günler: cumartesiyi formda beyan eden ve yarım günde çalışan uyarılmaz.
    nedenler = {}
    if ilk and son:
        cumartesi = bool(ek1) and eh_coz(ek1.cumartesi) is True
        nedenler = dict(gun_dokumu(ilk, son, cumartesi, True, secili))
    else:
        bulgular.append(Bulgu(None, "Staj tarihleri kayıtlı değil: tarih denetimi yapılamadı."))

    tarihli: dict[date, list[int]] = {}
    icerikler: dict[str, list[int]] = {}
    metinsiz = []
    for no, metin in enumerate(sayfalar, start=1):
        if _SABLON.search("\n".join(
            # İmza ve kaşe çizgileri kâğıtta doldurulur; gözle bakılır.
            s for s in metin.splitlines() if not re.search("imza|kase", _sade(s))
        )):
            bulgular.append(Bulgu(no, "Doldurulmamış şablon alanı."))
        if no == 1:
            continue
        if not metin.strip():
            metinsiz.append(no)
            continue
        if govde := _sade(_TARIH.sub("", metin)):
            icerikler.setdefault(govde, []).append(no)
        for yazi in dict.fromkeys(m.group(0) for m in _TARIH.finditer(metin)):
            g, _, a, y = _TARIH.fullmatch(yazi).groups()
            try:
                gun = date(int(y), int(a), int(g))
            except ValueError:
                bulgular.append(Bulgu(no, f"{yazi}: geçersiz tarih."))
                continue
            if no not in tarihli.setdefault(gun, []):
                tarihli[gun].append(no)
            if ilk and son:
                neden = nedenler.get(gun, "staj aralığı dışında") if ilk <= gun <= son else (
                    "staj aralığı dışında"
                )
                if neden:
                    bulgular.append(Bulgu(no, f"{gun:%d.%m.%Y}: {neden}."))

    for gun, nolar in tarihli.items():
        if len(nolar) > 1:
            liste = ", ".join(map(str, nolar))
            metin = f"{gun:%d.%m.%Y} tarihi birden fazla sayfada: {liste}."
            bulgular.append(Bulgu(nolar[0], metin))
    for nolar in icerikler.values():
        if len(nolar) > 1:
            liste = ", ".join(map(str, nolar))
            bulgular.append(Bulgu(nolar[0], f"Aynı içerikli sayfalar: {liste}."))

    if metinsiz:
        # Okunamayan sayfa varken "eksik gün" demek yanıltır.
        liste = ", ".join(map(str, metinsiz))
        bulgular.append(Bulgu(None, f"Metni okunamayan sayfalar: {liste}. Gözle bakın."))
    elif eksik := [g for g in beklenen if g not in tarihli]:
        bulgular.append(Bulgu(None, f"Sayfası olmayan iş günleri: {_gunler(eksik)}."))

    if not any(_BAGLANTI.match(u) for u in baglantilar) and not _BAGLANTI.search(sayfalar[-1]):
        bulgular.append(Bulgu(len(sayfalar), "Vlog bağlantısı bulunamadı."))
    return sorted(bulgular, key=lambda b: b.sayfa or 0)
