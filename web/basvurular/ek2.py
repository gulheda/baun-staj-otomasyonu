"""EK-2 web formu: öğrenci bilgileri ve tarihler EK-1'den, firma ve ödeme bilgileri EK-2'den."""

from django.utils.formats import number_format

from staj_denetim.ek2 import iban_bicimle

from .models import Ek2Formu


def ek2_degerleri(form: Ek2Formu) -> dict[str, str]:
    ek1 = form.basvuru.ek1_formu
    tarih = "%d.%m.%Y"
    return {
        "ad_soyad": ek1.ad_soyad,
        "tc_kimlik": ek1.tc_kimlik.partition("/")[0].strip(),
        "ogrenci_no": ek1.ogrenci_no,
        "bolum": "Bilgisayar Mühendisliği",
        "iletisim": f"{ek1.telefon}    E-posta: {ek1.eposta}",
        "vergi_no": form.vergi_no,
        "sgk_sicil_no": form.sgk_sicil_no,
        "vergi_dairesi": form.vergi_dairesi,
        "firma_adi": ek1.firma_adi,
        "calisan_sayisi": str(ek1.calisan_sayisi),
        "firma_telefonu": ek1.firma_telefonu,
        "firma_adresi": form.firma_adresi,
        "banka_sube": f"{form.banka} / {form.sube}",
        "iban": iban_bicimle(form.iban),
        "ucret": f"{number_format(form.aylik_ucret, 2, force_grouping=True)} TL (aylık)",
        "tarihler": (
            f"{ek1.baslangic:{tarih}} - {ek1.bitis:{tarih}}" if ek1.baslangic and ek1.bitis else ""
        ),
        # EK-1 ile aynı: her staj 20 gün.
        "gun_sayisi": "20",
    }
