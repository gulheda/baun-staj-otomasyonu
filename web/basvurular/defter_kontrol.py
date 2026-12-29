"""Staj defteri PDF'inin otomatik ön kontrolü (W-34). Yalnız uyarır; karar komisyonundur (K-21)."""

import re
import unicodedata
from collections import Counter
from datetime import date
from typing import NamedTuple

from staj_denetim.dogrulayicilar import eh_coz
from staj_denetim.takvim import gun_dokumu, is_gunleri

from .belgeler import pdf_metinleri
from .models import Basvuru

# Kalıplar _sade() çıktısında aranır (küçük harf, Türkçesiz, tek boşluk, "…" → "...").
# Hepsi doğrusal kalmalı: metin öğrencinin PDF'inden gelir.
_AYLAR = (
    "ocak subat mart nisan mayis haziran temmuz agustos eylul ekim kasim aralik".split()
)
_TARIH = re.compile(
    r"(?<![\d./-])(?P<gun>\d{1,2})(?:"
    r"(?P<ayrac> ?[./-] ?| )(?P<ay>\d{1,2})(?P=ayrac)(?P<yil>\d{4}|\d{2})"
    rf"| ?(?P<ay_adi>{'|'.join(_AYLAR)}) ?(?P<adli_yil>\d{{4}})"
    r")(?!\d)"
)
_GIRINIZ = re.compile(r"\[[^\[\]\n]*giriniz\]")
_NOKTALI = re.compile(r"\.{8,}")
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


def _tarihler(satir: str) -> list[tuple[str, date | None]]:
    """Satırdaki tarihler (yazıldığı gibi, gün); takvimde yoksa gün None."""
    bulunan, sonlar = [], []
    for m in _TARIH.finditer(satir):
        g, ay, yil = m["gun"], m["ay"], m["yil"]
        if m["ay_adi"]:
            ay, yil = _AYLAR.index(m["ay_adi"]) + 1, m["adli_yil"]
        elif len(yil) == 2:
            # "4.2.15" gibi bölüm numaraları tarih sayılmasın; boşluk ayracı 4 haneli yıl ister.
            if len(g) != 2 or len(ay) != 2 or m["ayrac"] == " ":
                continue
            yil = f"20{yil}"
        try:
            gun = date(int(yil), int(ay), int(g))
        except ValueError:
            gun = None
        sonlar.append(m.span())
        bulunan.append((m[0], gun))
    # "Staj: a - b" gibi aralık satırı gün bildirmez.
    for (_, son), (bas, _) in zip(sonlar, sonlar[1:], strict=False):
        ara = satir[son:bas].strip()
        if ara in {"-", "–", "—", "ile"} or "bitis" in ara:
            return []
    return bulunan


def _sablon_kalmis(satirlar: list[str]) -> bool:
    onceki = ""
    for satir in satirlar:
        if _GIRINIZ.search(satir):
            return True
        # İmza ve kaşe çizgileri kâğıtta doldurulur; etiket üst satırda da olabilir.
        if _NOKTALI.search(satir) and not re.search("imza|kase", f"{onceki} {satir}"):
            return True
        onceki = satir or onceki
    return False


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
    if not kapak:
        bulgular.append(Bulgu(1, "Kapak metni okunamadı, gözle bakın."))
    else:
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

    icerikler: dict[str, list[int]] = {}
    sayfa_tarihleri: dict[int, list[tuple[str, date | None]]] = {}
    metinsiz = []
    for no, metin in enumerate(sayfalar, start=1):
        satirlar = [_sade(s) for s in metin.splitlines()]
        if _sablon_kalmis(satirlar):
            bulgular.append(Bulgu(no, "Doldurulmamış şablon alanı."))
        if no == 1:
            continue
        if not metin.strip():
            metinsiz.append(no)
            continue
        if govde := " ".join(" ".join(_TARIH.sub("", s) for s in satirlar).split()):
            icerikler.setdefault(govde, []).append(no)
        sayfa_tarihleri[no] = [t for s in satirlar for t in _tarihler(s)]

    # Çoğu sayfada yinelenen tarih üst/alt bilgidir (imza, teslim), o günün kaydı değil.
    gorulme = Counter(g for ts in sayfa_tarihleri.values() for g in {g for _, g in ts if g})
    yinelenen = {g for g, n in gorulme.items() if n >= 3 and n > len(sayfa_tarihleri) / 2}
    tarihli: dict[date, list[int]] = {}
    for no, tarihler in sayfa_tarihleri.items():
        # Sayfanın günü ilk tarihidir. Yinelenen tarih ancak sayfada iki kez geçiyorsa gündür.
        kac = Counter(g for _, g in tarihler)
        adaylar = [t for t in tarihler if t[1] not in yinelenen] or [
            t for t in tarihler if kac[t[1]] > 1
        ]
        if not adaylar:
            continue
        yazi, gun = adaylar[0]
        if gun is None:
            bulgular.append(Bulgu(no, f"{yazi}: geçersiz tarih."))
            continue
        tarihli.setdefault(gun, []).append(no)
        if ilk and son:
            neden = "staj aralığı dışında"
            if ilk <= gun <= son:
                neden = nedenler.get(gun)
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
        liste = ", ".join(map(str, metinsiz))
        bulgular.append(Bulgu(None, f"Metni okunamayan sayfalar: {liste}. Gözle bakın."))
    if sayfa_tarihleri and (eksik := [g for g in beklenen if g not in tarihli]):
        ek = " (okunamayan sayfalarda olabilir)" if metinsiz else ""
        bulgular.append(Bulgu(None, f"Sayfası olmayan iş günleri{ek}: {_gunler(eksik)}."))

    if not any(_BAGLANTI.match(u) for u in baglantilar) and not _BAGLANTI.search(sayfalar[-1]):
        bulgular.append(Bulgu(len(sayfalar), "Vlog bağlantısı bulunamadı."))
    return sorted(bulgular, key=lambda b: b.sayfa or 0)
