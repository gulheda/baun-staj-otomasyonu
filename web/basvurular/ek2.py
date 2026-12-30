"""EK-2 web formu: öğrenci bilgileri ve tarihler EK-1'den, firma ve ödeme bilgileri EK-2'den."""

from django.forms import model_to_dict
from django.utils.formats import number_format

from staj_denetim.ek2 import iban_bicimle

from .forms import Ek2GirisFormu
from .models import Basvuru, Belge, Ek2Formu


def ek2_eksigi(basvuru: Basvuru, belgeler: dict[str, Belge]) -> str | None:
    """EK-2'de eksik olanın adı; tamamsa (ya da gerekmiyorsa) None. Yalnız EK2_ENGELLER açıkken
    (eski K-35) gönderimi ve onayı durdurur; K-38 ile varsayılan kapalı.

    Web akışında geçerli bir EK-2 formu, ondan oluşturulmuş EK-2 ve imzalı nüsha birlikte aranır;
    eski PDF akışında (EK-2 formu yok) yalnız imzalı nüsha.
    """
    if not basvuru.ek2_gerekli:
        return None
    if not basvuru.model_akisi:
        kayit = getattr(basvuru, "ek2_formu", None)
        if (
            kayit is None
            or not Ek2GirisFormu(model_to_dict(kayit), instance=kayit).is_valid()
            or Belge.Tur.EK2_URETILEN not in belgeler
        ):
            return "EK-2 formu"
    if Belge.Tur.EK2_PDF not in belgeler:
        return "İmzalı EK-2"
    return None


def ek2_degerleri(form: Ek2Formu) -> dict[str, str]:
    ek1 = form.basvuru.ek1_formu
    tarih = "%d.%m.%Y"
    return {
        "ad_soyad": ek1.ad_soyad,
        "tc_kimlik": ek1.tc_kimlik.partition("/")[0].strip(),
        "dogum_tarihi": f"{form.dogum_tarihi:{tarih}}",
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
