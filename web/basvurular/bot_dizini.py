import re
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import closing
from dataclasses import dataclass
from os import walk
from os.path import relpath
from pathlib import Path
from unicodedata import normalize

from django.conf import settings

_BASLIK = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*#*\s*$")
_SOZCUK = re.compile(r"[^\W_]+")
# "ek1", "EK-1" ve "ek - 1" hem dizinde hem sorguda "ek 1" olur.
_BELGE_KODU = re.compile(r"\bek\s*[-‐‑–—]?\s*(\d+[a-z]?)\b")
_TURKCE_HARFLER = str.maketrans("Iİ", "ıi")
_SORU_SOZCUKLERI = frozenset(
    {
        "acaba",
        "bir",
        # Konu taşımayan soru fiilleri: kökleri "basılmışsa" gibi ilgisiz bölümleri öne çıkarır.
        "basılır",
        "basılmalı",
        "basmalıyım",
        "bu",
        "da",
        "de",
        "hangi",
        "için",
        "ile",
        "mi",
        "mı",
        "mu",
        "mü",
        "nasıl",
        "ne",
        "nedir",
        "nerede",
        "nereye",
        "olur",
        "şu",
        "var",
        "ve",
        "veya",
        "yok",
    }
)
_BOYUT = 800
_ORTUSME = 100
_UZANTILAR = {".md", ".txt"}


@dataclass(frozen=True)
class Parca:
    dosya: str
    baslik: str
    metin: str


def _turkce_kucult(metin: str) -> str:
    metin = normalize("NFC", metin).translate(_TURKCE_HARFLER).lower()
    return _BELGE_KODU.sub(r"ek \1", metin)


def _yasak_ad(ad: str) -> bool:
    ad = ad.casefold()
    return ad == "veri" or "gercek" in ad


def _yasak_yol(yol: Path, kok: Path) -> bool:
    # Yalnız proje köküne göre bileşenler: kökün üstündeki klasör adları sayılmaz.
    return any(map(_yasak_ad, Path(relpath(yol, kok)).parts))


def _guvenli_yol(yol: Path) -> Path:
    kok = settings.BASE_DIR.parent
    yol = kok / yol
    if not _yasak_yol(yol, kok):
        cozulmus = yol.resolve()
        if not _yasak_yol(cozulmus, kok.resolve()):
            return cozulmus
    raise ValueError("Bilgi kaynağı veya dizin yolu ‘veri’ ya da ‘gercek’ içeremez.")


def _dizin_yolu() -> Path:
    return _guvenli_yol(Path(settings.BOT_DIZIN_YOLU))


def _klasor_hatasini_yukselt(hata: OSError) -> None:
    raise hata


def _bilgi_dosyalari() -> Iterator[Path]:
    for girdi in settings.BOT_BILGI_DOSYALARI:
        yol = _guvenli_yol(Path(girdi))
        if yol.is_dir():
            for klasor, alt_klasorler, dosyalar in walk(yol, onerror=_klasor_hatasini_yukselt):
                alt_klasorler[:] = sorted(ad for ad in alt_klasorler if not _yasak_ad(ad))
                for dosya in sorted(dosyalar):
                    aday = Path(klasor, dosya)
                    if aday.suffix.lower() in _UZANTILAR:
                        yield _guvenli_yol(aday)
        elif yol.suffix.lower() in _UZANTILAR and yol.is_file():
            yield yol
        else:
            raise ValueError("Bilgi kaynağı bir Markdown veya metin dosyası ya da klasör olmalı.")


def _bolumler(metin: str, varsayilan: str) -> Iterator[tuple[str, str, str]]:
    basliklar: dict[int, str] = {}
    satirlar: list[str] = []
    for satir in metin.splitlines():
        eslesme = _BASLIK.match(satir)
        if eslesme is None:
            satirlar.append(satir)
            continue
        yield from _bolum(basliklar, satirlar, varsayilan)
        duzey = len(eslesme[1])
        basliklar = {sira: baslik for sira, baslik in basliklar.items() if sira < duzey}
        basliklar[duzey] = eslesme[2]
        satirlar = []
    yield from _bolum(basliklar, satirlar, varsayilan)


def _bolum(
    basliklar: dict[int, str], satirlar: list[str], varsayilan: str
) -> Iterator[tuple[str, str, str]]:
    baslik_yolu = " › ".join(basliklar.values()) or varsayilan
    son_baslik = next(reversed(basliklar.values()), varsayilan)
    metin = "\n".join(satirlar).strip()
    while len(metin) > _BOYUT:
        bitis = max(
            metin.rfind("\n", _BOYUT - _ORTUSME, _BOYUT),
            metin.rfind(" ", _BOYUT - _ORTUSME, _BOYUT),
        )
        bitis = bitis if bitis > 0 else _BOYUT
        yield baslik_yolu, son_baslik, metin[:bitis].strip()
        metin = metin[bitis - _ORTUSME :].lstrip()
    if metin:
        yield baslik_yolu, son_baslik, metin


def dizinle() -> int:
    dizin = _dizin_yolu()
    dosyalar = dict.fromkeys(_bilgi_dosyalari())
    satirlar = []
    for dosya in dosyalar:
        metin = _guvenli_yol(dosya).read_text(encoding="utf-8-sig")
        satirlar.extend(
            (
                dosya.name,
                baslik,
                parca,
                _turkce_kucult(son_baslik),
                _turkce_kucult(parca),
                _turkce_kucult(baslik),
            )
            for baslik, son_baslik, parca in _bolumler(metin, dosya.stem)
        )

    with closing(sqlite3.connect(dizin)) as baglanti, baglanti:
        baglanti.execute("BEGIN")
        baglanti.execute("DROP TABLE IF EXISTS parcalar")
        baglanti.execute("""
            CREATE VIRTUAL TABLE parcalar USING fts5(
                dosya UNINDEXED, baslik UNINDEXED, metin UNINDEXED, arama_baslik, arama_metin,
                arama_yol, tokenize='unicode61 remove_diacritics 0'
            )
        """)
        baglanti.executemany("INSERT INTO parcalar VALUES (?, ?, ?, ?, ?, ?)", satirlar)
    return len(satirlar)


def _terim(soz: str) -> str:
    # shortcut: ekleri sondan 3 harf keserek atar; isabet yetmezse gerçek bir Türkçe kök bulucu.
    if len(soz) < 5:
        return f'"{soz}"'
    return f'"{soz[: max(4, len(soz) - 3)]}"*'


def _terimler(soru: str) -> tuple[list[str], list[str]]:
    """(belge kodu terimleri, konu terimleri); yalnız harf ve rakam dizileri alıntılanır."""
    kodlar = dict.fromkeys(f'"{eslesme[0]}"' for eslesme in _BELGE_KODU.finditer(soru))
    sozler = _SOZCUK.findall(_BELGE_KODU.sub(" ", soru))
    konu = dict.fromkeys(
        _terim(soz) for soz in sozler if len(soz) > 1 and soz not in _SORU_SOZCUKLERI
    )
    return list(kodlar), list(konu)


def parcalari_bul(soru: str) -> list[Parca]:
    kodlar, terimler = _terimler(_turkce_kucult(soru))
    # FTS işleçleri metin olarak aranır.
    belge = " OR ".join(kodlar)
    with closing(sqlite3.connect(f"{_dizin_yolu().as_uri()}?mode=ro", uri=True)) as baglanti:
        konu = " OR ".join(terimler)
        # Form kodu bağlamı sıralar. Tek başına her bölümün soru konusuyla eşleşmesini sağlamaz.
        sorgu = f"{{arama_baslik arama_metin}}: ({konu})" if konu else belge
        if not sorgu:
            return []
        satirlar = baglanti.execute(
            """
            SELECT dosya, baslik, metin FROM parcalar WHERE parcalar MATCH ?
            ORDER BY rowid IN (SELECT rowid FROM parcalar WHERE parcalar MATCH ?) DESC,
                     bm25(parcalar, 0, 0, 0, 2, 1, 0), rowid LIMIT 4
            """,
            (sorgu, belge or '""'),
        )
        return [Parca(*satir) for satir in satirlar]


def kota_ayir(kullanici_id: int, simdi: float) -> bool:
    with closing(sqlite3.connect(_dizin_yolu())) as baglanti, baglanti:
        baglanti.execute("BEGIN IMMEDIATE")
        baglanti.execute("""
            CREATE TABLE IF NOT EXISTS soru_sayaci (
                kullanici INTEGER NOT NULL, zaman REAL NOT NULL
            )
        """)
        baglanti.execute("DELETE FROM soru_sayaci WHERE zaman <= ?", (simdi - 3600,))
        eklenen = baglanti.execute(
            """
            INSERT INTO soru_sayaci (kullanici, zaman)
            SELECT ?, ? WHERE (SELECT count(*) FROM soru_sayaci WHERE kullanici = ?) < 20
            """,
            (kullanici_id, simdi, kullanici_id),
        )
        return eklenen.rowcount == 1


def sss_dizinle(satirlar: Iterable[tuple[int, str]]) -> None:
    """Sık sorulanlar (komisyonun onayladığı sorular) ayrı FTS5 tablosunda: (kimlik, soru)."""
    with closing(sqlite3.connect(_dizin_yolu())) as baglanti, baglanti:
        baglanti.execute("BEGIN IMMEDIATE")
        baglanti.execute("DROP TABLE IF EXISTS sss")
        baglanti.execute(
            "CREATE VIRTUAL TABLE sss USING fts5(kimlik UNINDEXED, soru, "
            "tokenize='unicode61 remove_diacritics 0')"
        )
        baglanti.executemany(
            "INSERT INTO sss VALUES (?, ?)",
            ((kimlik, _turkce_kucult(soru)) for kimlik, soru in satirlar),
        )


def sss_bul(soru: str) -> int | None:
    """Güçlü eşleşme: sorunun tüm konu ve belge kodu terimleri kayıtlı soruda geçer."""
    kodlar, terimler = _terimler(_turkce_kucult(soru))
    # shortcut: "güçlü" = tüm terimler (AND); yanlış eşleşme görülürse bm25 eşiği eklenir.
    if len(terimler) < 2:
        return None
    with closing(sqlite3.connect(f"{_dizin_yolu().as_uri()}?mode=ro", uri=True)) as baglanti:
        if not baglanti.execute(
            "SELECT 1 FROM sqlite_master WHERE name = 'sss'"
        ).fetchone():
            return None
        satir = baglanti.execute(
            "SELECT kimlik FROM sss WHERE sss MATCH ? ORDER BY bm25(sss), rowid LIMIT 1",
            (" AND ".join(kodlar + terimler),),
        ).fetchone()
    return satir[0] if satir else None
