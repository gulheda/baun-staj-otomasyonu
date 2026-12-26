"""EK-1 web formu ile denetim motoru arasındaki veri dönüşümleri."""

from datetime import date

from staj_denetim.alanlar import BaslikKutusu, Ek1Alanlari
from staj_denetim.hat import alan_maddesi
from staj_denetim.kurallar.kase import KaseOkumasi
from staj_denetim.kurallar.model_maddeleri import EK1A_BASLIK_KUTUSU
from staj_denetim.kurallar.temel import sonuc
from staj_denetim.sonuc import Karar, KuralSonucu

from .models import Ek1Formu

MADDE_ALANLARI = {
    1: ("ogrenci_no",),
    2: ("ad_soyad",),
    3: ("tc_kimlik", "uyruk"),
    4: ("eposta", "telefon"),
    5: ("firma_adi",),
    6: ("faaliyet_alani",),
    7: ("firma_telefonu",),
    8: ("firma_epostasi",),
    11: ("yurt_disi",),
    12: ("baslangic", "bitis"),
    13: ("cumartesi",),
    14: ("ucret",),
    15: ("yetkili_ad_soyad",),
    16: ("yetkili_unvan",),
    17: ("yetkili_eposta",),
    18: ("yetkili_telefon",),
    26: ("baslangic", "bitis"),
}


_EK1_BASLIK_KUTUSU = BaslikKutusu(
    dokuman_no="KDYS.FR.0296",
    ilk_yayin_tarihi="19.03.2025",
    revizyon_tarihi="08.07.2026",
    revizyon_no="01",
    sayfa_no="1/1",
)


def staj_gunleri(form: Ek1Formu) -> tuple[int, ...] | None:
    """Dönem stajında belgeye ve kurallara giden staj günleri; yaz stajında None."""
    gunler = form.basvuru.staj_gunleri
    return None if gunler is None else tuple(gunler)


def ek1_alanlari(form: Ek1Formu) -> Ek1Alanlari:
    kase = KaseOkumasi(var=None, metin=None)
    donem = form.basvuru.donem_staji
    return Ek1Alanlari(
        sag_ust_ibare="EK-1A" if donem else "EK-1",
        baslik_metni=(
            "ZORUNLU STAJ KABUL FORMU (Dönem İçi)"
            if donem
            else "ZORUNLU STAJ KABUL  FORMU (Yaz stajı)"
        ),
        baslik_kutusu=EK1A_BASLIK_KUTUSU if donem else _EK1_BASLIK_KUTUSU,
        ogrenci_no=form.ogrenci_no,
        ad_soyad=form.ad_soyad,
        tc_kimlik=form.tc_kimlik,
        uyruk=form.uyruk,
        eposta=form.eposta,
        telefon=form.telefon,
        firma_adi=form.firma_adi,
        faaliyet_alani=form.faaliyet_alani,
        firma_telefonu=form.firma_telefonu,
        firma_epostasi=form.firma_epostasi,
        calisan_sayisi=str(form.calisan_sayisi),
        calisan_sayisi_deger=form.calisan_sayisi,
        muhendis_sayisi_alani=f"{form.muhendis_sayisi} ({', '.join(form.muhendis_alanlari)})",
        muhendis_sayisi_deger=form.muhendis_sayisi,
        muhendis_alanlari=form.muhendis_alanlari,
        firma_kasesi=kase,
        yurt_disi=form.yurt_disi,
        baslangic=form.baslangic.strftime("%d.%m.%Y") if form.baslangic else "",
        bitis=form.bitis.strftime("%d.%m.%Y") if form.bitis else "",
        gun_sayisi_alani="20 gün",
        cumartesi=form.cumartesi,
        ucret=form.ucret,
        yetkili_ad_soyad=form.yetkili_ad_soyad,
        yetkili_unvan=form.yetkili_unvan,
        yetkili_eposta=form.yetkili_eposta,
        yetkili_telefon=form.yetkili_telefon,
        yetkili_kasesi=kase,
        onay_tarihi="",
    )


def form_sonuclari(form: Ek1Formu, bugun: date) -> list[KuralSonucu]:
    alan = ek1_alanlari(form)
    # K-07: beyanı 13'te ve belgede koru, komisyon onayına kadar 26'da sayma.
    hesap = alan.model_copy(update={"cumartesi": "H"})
    donem = form.basvuru.donem_staji
    maddeler = [
        alan_maddesi(
            no,
            hesap if no == 26 else alan,
            yukleme_tarihi=None,
            bugun=bugun,
            donem_staji=donem,
            staj_gunleri=staj_gunleri(form),
        )
        for no in MADDE_ALANLARI
    ]
    maddeler.extend(
        sonuc(no, Karar.DOGRU, "Sistem tarafından sağlandı", {}) for no in (0, 9, 10, 25)
    )
    maddeler.extend(
        sonuc(no, Karar.BELIRSIZ, "Komisyon üyesi imzalı nüshada kontrol edecek", {})
        for no in (19, 20, 21, 22)
    )
    return sorted(maddeler, key=lambda m: m.madde)
