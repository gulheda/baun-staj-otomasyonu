import re
from dataclasses import dataclass
from datetime import date
from typing import Literal
from unicodedata import normalize


@dataclass(frozen=True)
class TarihSonucu:
    tarih: date | None = None
    hata: str | None = None
    belirsiz: bool = False


_AYLAR = {
    "ocak": 1,
    "şubat": 2,
    "mart": 3,
    "nisan": 4,
    "mayıs": 5,
    "haziran": 6,
    "temmuz": 7,
    "ağustos": 8,
    "eylül": 9,
    "ekim": 10,
    "kasım": 11,
    "aralık": 12,
}
_UNVANLAR = (
    ("prof.", "dr."),
    ("doç.", "dr."),
    ("öğr.", "gör."),
    ("arş.", "gör."),
    ("mak.", "müh."),
    ("dr.",),
    ("av.",),
    ("müh.",),
)


def _turkce_kucult(deger: str) -> str:
    return normalize("NFC", deger).replace("İ", "i").replace("I", "ı").casefold()


def bos_mu(deger: str | None) -> bool:
    return (deger or "").strip().casefold() in {"", "-", "—", "yok"}


def eh_coz(deger: str | None) -> bool | None:
    return {"e": True, "evet": True, "h": False, "hayır": False}.get(
        _turkce_kucult((deger or "").strip())
    )


def tarih_coz(deger: str | None) -> TarihSonucu:
    if bos_mu(deger):
        return TarihSonucu(hata="Tarih için ayrılan alan boş.")

    metin = (deger or "").strip()
    sayisal = re.fullmatch(r"([0-9]{1,2})\s*([./-])\s*([0-9]{1,2})\s*\2\s*([0-9]{2,4})", metin)
    if sayisal:
        gun, _, ay, yil = sayisal.groups()
        ay_numarasi = int(ay)
    else:
        yazili = re.fullmatch(r"([0-9]{1,2})\s+(\S+)\s+([0-9]{2,4})", metin)
        if not yazili:
            return TarihSonucu(hata="Tarih gün, ay, yıl sırasıyla yazılmalıdır.")
        gun, ay, yil = yazili.groups()
        ay_numarasi = _AYLAR.get(_turkce_kucult(ay))
        if ay_numarasi is None:
            return TarihSonucu(hata="Ay adı Türkçe bir takvim ayı olmalıdır.")

    if len(yil) == 3:
        return TarihSonucu(hata="Yıl iki veya dört haneli yazılmalıdır.")

    takvim_yili = 2000 + int(yil) if len(yil) == 2 else int(yil)
    try:
        tarih = date(takvim_yili, ay_numarasi, int(gun))
    except ValueError:
        return TarihSonucu(hata="Yazılan tarih takvimde yok.")

    return TarihSonucu(tarih=tarih)


def eposta_gecerli(deger: str | None) -> bool:
    metin = deger or ""
    yerel_ad, _, alan_adi = metin.partition("@")
    return (
        metin.count("@") == 1
        and bool(yerel_ad)
        and "." in alan_adi
        and not any(karakter.isspace() for karakter in metin)
    )


def telefon_normallestir(deger: str | None) -> str:
    numara = re.sub(r"[\s().-]", "", deger or "")
    for on_ek in ("+90", "90", "0"):
        if numara.startswith(on_ek):
            return numara.removeprefix(on_ek)
    return numara


def telefon_turu(deger: str | None) -> Literal["cep", "sabit", "850", "444", "gecersiz"]:
    numara = telefon_normallestir(deger)
    if not numara.isascii() or not numara.isdecimal():
        return "gecersiz"
    if len(numara) == 7 and numara.startswith("444"):
        return "444"
    if len(numara) == 10:
        if numara.startswith("5"):
            return "cep"
        if numara.startswith(("2", "3", "4")):
            return "sabit"
        if numara.startswith("850"):
            return "850"
    return "gecersiz"


def yabanci_telefon_mu(deger: str | None) -> bool:
    """+49 30 123456 ya da 0049…: Türkiye (+90) dışı uluslararası numara (yurt dışı stajı)."""
    numara = re.sub(r"[\s().-]", "", deger or "")
    return re.fullmatch(r"(?:\+|00)(?!90)[1-9][0-9]{6,14}", numara) is not None


def telefonlari_ayir(deger: str | None) -> list[str]:
    parcalar = re.split(r"[/,;]|\b(?:veya|ve)\b", deger or "", flags=re.IGNORECASE)
    return [parca for parca in map(str.strip, parcalar) if parca]


def dahili_mi(deger: str | None) -> bool:
    numara = re.sub(r"^\s*(?:dahili|dah\.|ext\.?)\s*:?", "", deger or "", flags=re.IGNORECASE)
    # Baştaki sıfırlar ve 90, dahili numaranın parçasıdır.
    numara = re.sub(r"[\s().-]", "", numara)
    return re.fullmatch(r"[0-9]{2,6}", numara) is not None


def tc_kimlik_hatasi(deger: str | None) -> str | None:
    if bos_mu(deger):
        return "T.C. kimlik numarası yazılmamış (alan boş)."

    numara, ayrac, ek = (deger or "").partition("/")
    numara = numara.strip()
    if ayrac:
        ek = ek.strip()
        if not ek:
            return "T.C. kimlik numarasından sonra açıklamasız eğik çizgi var."
        uyruk_eki = "".join(_turkce_kucult(ek).split()).replace("ı", "i").removesuffix(".")
        if uyruk_eki not in {"t.c", "tc", "türk", "türkiye", "tr"}:
            return f"Eğik çizgiden sonraki {ek!r} metni geçerli bir uyruk eki değil."
    if not numara.isascii() or not numara.isdecimal():
        return "T.C. kimlik numarası yalnızca rakamlardan oluşmalıdır."
    if len(numara) != 11:
        return f"T.C. kimlik numarası {len(numara)} hane, 11 hane olmalıdır."
    if numara.startswith("0"):
        return "T.C. kimlik numarasının ilk hanesi 0 olamaz."

    haneler = [int(rakam) for rakam in numara]
    if (7 * sum(haneler[0:9:2]) - sum(haneler[1:8:2])) % 10 != haneler[9]:
        return "T.C. kimlik numarasının 10. hanesi sağlama hesabıyla eşleşmiyor."
    if sum(haneler[:10]) % 10 != haneler[10]:
        return "T.C. kimlik numarasının 11. hanesi sağlama hesabıyla eşleşmiyor."
    return None


def tc_kimlik_gecerli(deger: str | None) -> bool:
    return tc_kimlik_hatasi(deger) is None


def ogrenci_no_gecerli(deger: str | None, bugun: date) -> tuple[bool, str]:
    if bos_mu(deger):
        return False, "Öğrenci numarası yazılmamış (alan boş)."

    numara = (deger or "").strip()
    if not numara.isascii() or not numara.isdecimal():
        return False, "Öğrenci numarası yalnızca rakamlardan oluşmalıdır."
    if len(numara) != 12:
        return False, f"Öğrenci numarası {len(numara)} hane, 12 hane olmalıdır."
    if numara[4:9] != "13709":
        return False, f"Öğrenci numarasındaki kod {numara[4:9]}, 13709 olmalıdır."

    yil = int(numara[:4])
    if yil < 2015:
        return False, f"Giriş yılı {yil}, 2015'ten önce olamaz."
    if yil > bugun.year:
        return False, f"Giriş yılı {yil}, içinde bulunulan {bugun.year} yılını aşamaz."
    return True, f"Öğrenci numarası 12 haneli, kodu 13709 ve giriş yılı {yil}."


def ad_soyad_gecerli(deger: str | None, unvan_izinli: bool = False) -> tuple[bool, str]:
    if bos_mu(deger):
        return False, "Ad soyad yazılmamış (alan boş)."

    metin = normalize("NFC", (deger or "").strip())
    sozcukler = tuple(sozcuk for sozcuk in metin.split(" ") if sozcuk)
    if unvan_izinli:
        kucuk_sozcukler = tuple(_turkce_kucult(sozcuk) for sozcuk in sozcukler)
        for unvan in _UNVANLAR:
            if kucuk_sozcukler[: len(unvan)] == unvan:
                sozcukler = sozcukler[len(unvan) :]
                break

    if len(sozcukler) < 2:
        return False, "Ad soyad için en az iki sözcük yazılmalıdır."

    tam_sozcuk_sayisi = 0
    for sozcuk in sozcukler:
        if sozcuk.isalpha():
            if len(sozcuk) < 2:
                return False, "Ad soyaddaki her sözcük en az iki harf içermelidir."
            tam_sozcuk_sayisi += 1
        elif not (unvan_izinli and sozcuk[:1].isalpha() and sozcuk[1:] == "."):
            return False, "Ad soyaddaki sözcükler yalnızca harflerden oluşmalıdır."

    if tam_sozcuk_sayisi == 0:
        return False, "Ad soyad yalnızca baş harflerden oluşamaz."
    return True, "Ad soyad en az iki sözcük içeriyor ve yazım koşullarına uyuyor."
