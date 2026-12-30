"""EK-2 (KDYS.FR.0298) gereklilik kararı ve kesin alan denetimleri."""

import re

from staj_denetim.dogrulayicilar import tc_kimlik_hatasi


def ek2_gerekli(kamu_kurumu: str, ucret: str, devlet_katkisi: str) -> bool:
    """K-38: ücretli, kamu dışı ve işyeri ücretin bir kısmını devletten (İşsizlik Fonu)
    isteyecekse EK-2 gerekir. E/H yanıtları; cevapsız soru "gerekmez" sayılır."""
    return (kamu_kurumu, ucret, devlet_katkisi) == ("H", "E", "E")


def iban_hatasi(iban: str) -> str | None:
    """TR IBAN: 26 karakter ve mod-97 kontrol toplamı (boşluksuz, büyük harf verilir)."""
    if not re.fullmatch(r"TR[0-9]{24}", iban):
        return "IBAN TR ile başlamalı ve 26 karakter olmalı."
    sayi = int("".join(str(int(c, 36)) for c in iban[4:] + iban[:4]))
    return None if sayi % 97 == 1 else "IBAN kontrol haneleri tutmuyor."


def vergi_no_hatasi(no: str) -> str | None:
    """10 haneli VKN algoritması; 11 haneli girilirse T.C. kimlik algoritması."""
    if re.fullmatch(r"[0-9]{11}", no):
        return tc_kimlik_hatasi(no)
    if not re.fullmatch(r"[0-9]{10}", no):
        return "Vergi numarası 10 hane (şahıs firmasında 11 haneli T.C. kimlik no) olmalı."
    toplam = 0
    for i, hane in enumerate(map(int, no[:9])):
        ara = (hane + 9 - i) % 10
        toplam += 9 if ara == 9 else (ara * 2 ** (9 - i)) % 9
    return None if (10 - toplam % 10) % 10 == int(no[9]) else "Vergi numarası geçersiz."


def sgk_sicil_temizle(no: str) -> str:
    return re.sub(r"[\s.\-/]", "", no)


def sgk_sicil_hatasi(no: str) -> str | None:
    """Temizlenmiş SGK işyeri sicil numarası: yalnız rakam, 26 hane."""
    if re.fullmatch(r"[0-9]{26}", no):
        return None
    return "SGK işyeri sicil numarası 26 rakam olmalı."


def iban_bicimle(iban: str) -> str:
    return " ".join(iban[i : i + 4] for i in range(0, len(iban), 4))
