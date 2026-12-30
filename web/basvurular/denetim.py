from datetime import timedelta
from typing import Any

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import F, QuerySet
from django.utils import timezone
from django.utils.module_loading import import_string
from pydantic import field_validator

from staj_denetim.ayarlar import Ayarlar, GuvenlikHatasi, model_adresini_dogrula
from staj_denetim.hat import belge_denetle
from staj_denetim.model_istemcisi import ModelIstemcisi, OpenAIUyumluIstemci
from staj_denetim.sentetik.uretici import ek1_docx_uret, ek2_docx_uret
from staj_denetim.sonuc import BelgeDenetimSonucu, Karar, KuralSonucu

from .belgeler import belge_islemi, belge_kaydet, pdf_donustur
from .ek1 import ek1_alanlari, staj_gunleri
from .ek2 import ek2_degerleri
from .models import (
    Basvuru,
    Belge,
    DenetimIsi,
    DenetimSonucu,
    Ek1Formu,
    Ek2Formu,
    MaddeSonucu,
    OtomatikIslem,
    nulsuz,
)

_URETIM_ISLERI = (DenetimIsi.Tur.EK1_URETIM, DenetimIsi.Tur.EK2_URETIM)

_DENEME_SINIRI = 3


class WebAyarlar(Ayarlar):
    @field_validator("model_url")
    @classmethod
    def adresi_dogrula(cls, adres: str) -> str:
        model_adresini_dogrula(adres, sentetik_moda_izin_ver=False)
        return adres


class ModelCagrisiHatasi(Exception):
    """Motorun belirsiz sonuç olarak ele aldığı istemci hatalarını işçiye taşır."""


class IsciIstemcisi:
    def __init__(self, istemci: ModelIstemcisi) -> None:
        self.istemci = istemci

    def tamamla(
        self,
        istem: str,
        goruntuler: list[bytes] | None = None,
        json_semasi: dict[str, Any] | None = None,
    ) -> str:
        try:
            return self.istemci.tamamla(istem, goruntuler=goruntuler, json_semasi=json_semasi)
        except GuvenlikHatasi:
            raise
        except Exception as hata:
            raise ModelCagrisiHatasi(type(hata).__name__) from hata


def _istemciyi_olustur() -> ModelIstemcisi:
    ayarlar = WebAyarlar()
    fabrika_yolu = getattr(settings, "DENETIM_ISTEMCI_FABRIKASI", None)
    fabrika = import_string(fabrika_yolu) if fabrika_yolu else OpenAIUyumluIstemci
    return IsciIstemcisi(fabrika(ayarlar))


def bekleyen_isi_al() -> DenetimIsi | None:
    simdi = timezone.now()
    zaman_asimi = timedelta(minutes=settings.DENETIM_IS_ZAMAN_ASIMI_DAKIKA)
    takilanlar = DenetimIsi.objects.filter(
        durum=DenetimIsi.Durum.CALISIYOR, alinma_zamani__lt=simdi - zaman_asimi
    )
    takilanlar.filter(deneme_sayisi__lt=_DENEME_SINIRI).update(
        durum=DenetimIsi.Durum.BEKLIYOR, alinma_zamani=None, guncelleme=simdi
    )
    takilanlar.filter(deneme_sayisi__gte=_DENEME_SINIRI).update(
        durum=DenetimIsi.Durum.HATA,
        hata_metni="Son denetim denemesi zaman aşımına uğradı.",
        alinma_zamani=None,
        guncelleme=simdi,
    )
    bekleyenler = DenetimIsi.objects.filter(
        durum=DenetimIsi.Durum.BEKLIYOR, deneme_sayisi__lt=_DENEME_SINIRI
    )
    if not settings.ON_KONTROL_MODEL:
        bekleyenler = bekleyenler.filter(tur__in=_URETIM_ISLERI)
    while (is_id := bekleyenler.order_by("pk").values_list("pk", flat=True).first()) is not None:
        with transaction.atomic():
            # Koşullu UPDATE işi PostgreSQL ve SQLite'ta tek bir işçiye verir.
            alinma = timezone.now()
            if bekleyenler.filter(pk=is_id).update(
                durum=DenetimIsi.Durum.CALISIYOR,
                deneme_sayisi=F("deneme_sayisi") + 1,
                alinma_zamani=alinma,
                guncelleme=alinma,
            ):
                return DenetimIsi.objects.select_related("belge").get(pk=is_id)
    return None


def _aktif_deneme(is_: DenetimIsi) -> QuerySet[DenetimIsi]:
    # Yeniden kuyruğa alınan işin eski denemesi durum veya sonuç yazamaz.
    return DenetimIsi.objects.filter(
        pk=is_.pk,
        durum=DenetimIsi.Durum.CALISIYOR,
        deneme_sayisi=is_.deneme_sayisi,
        alinma_zamani=is_.alinma_zamani,
    )


def maddeleri_kaydet(
    belge: Belge, sonuclar: list[KuralSonucu], is_: DenetimIsi | None = None
) -> list[MaddeSonucu]:
    sonuc = DenetimSonucu.objects.create(denetim_isi=is_, belge=belge)
    # bulk_create pre_save çalıştırmaz; PDF ve model kaynaklı metin burada ayıklanır.
    return MaddeSonucu.objects.bulk_create(
        [MaddeSonucu(sonuc=sonuc, **nulsuz(madde.model_dump(mode="json"))) for madde in sonuclar]
    )


@transaction.atomic
def _sonucu_kaydet(is_: DenetimIsi, denetim: BelgeDenetimSonucu) -> None:
    if not _aktif_deneme(is_).update(
        durum=DenetimIsi.Durum.BITTI, hata_metni="", alinma_zamani=None, guncelleme=timezone.now()
    ):
        return
    is_.durum = DenetimIsi.Durum.BITTI
    maddeler = maddeleri_kaydet(is_.belge, denetim.sonuclar, is_)

    basvuru = Basvuru.objects.select_for_update().get(pk=is_.basvuru_id)
    if (
        basvuru.durum != Basvuru.Durum.ON_KONTROLDE
        or not basvuru.belgeler.filter(pk=is_.belge_id, etkin=True).exists()
        or DenetimIsi.objects.filter(basvuru=basvuru, pk__gt=is_.pk).exists()
    ):
        return
    if any(
        madde.etiket is MaddeSonucu.Etiket.DURDUR
        or (madde.madde == 0 and madde.karar == Karar.KAPSAM_DISI)
        for madde in maddeler
    ):
        basvuru.on_kontrol_duzeltme(OtomatikIslem.ON_KONTROL)
    else:
        basvuru.on_kontrol_temiz(OtomatikIslem.ON_KONTROL)
    basvuru.save(update_fields=["durum"])


def _form_uret(is_: DenetimIsi) -> None:
    if is_.tur == DenetimIsi.Tur.EK2_URETIM:
        ek2 = Ek2Formu.objects.select_related("basvuru__ek1_formu").get(basvuru_id=is_.basvuru_id)
        docx, ad, tur = ek2_docx_uret(ek2_degerleri(ek2)), "EK-2", Belge.Tur.EK2_URETILEN
    else:
        form = Ek1Formu.objects.get(basvuru_id=is_.basvuru_id)
        docx = ek1_docx_uret(ek1_alanlari(form), staj_gunleri(form))
        ad, tur = form.basvuru.form_adi, Belge.Tur.EK1_URETILEN
    pdf = pdf_donustur(docx)
    dosya = ContentFile(pdf or docx, name=f"{ad}.pdf" if pdf else f"{ad}.docx")
    belge = Belge(tur=tur)
    with belge_islemi(belge):
        basvuru = Basvuru.objects.select_for_update().get(pk=is_.basvuru_id)
        # Dönüşüm sırasında form değiştiyse eski deneme artık etkin değildir.
        if not _aktif_deneme(is_).update(
            durum=DenetimIsi.Durum.BITTI,
            hata_metni="",
            alinma_zamani=None,
            guncelleme=timezone.now(),
        ):
            return
        belge.basvuru = basvuru
        belge.yukleyen_id = basvuru.ogrenci_id
        belge_kaydet(belge, dosya)
        is_.belge = belge
        is_.durum = DenetimIsi.Durum.BITTI
        is_.save(update_fields=["belge"])


def isi_yurut(is_: DenetimIsi) -> None:
    try:
        if is_.tur in _URETIM_ISLERI:
            _form_uret(is_)
            return
        # Eski kuyruk kaydı veya yanlış belge bağlantısı taramayı modele taşımamalı.
        if (
            not settings.ON_KONTROL_MODEL
            or is_.tur != DenetimIsi.Tur.MODEL
            or not is_.belge
            or is_.belge.tur != Belge.Tur.EK1_PDF
            or is_.belge.basvuru_id != is_.basvuru_id
            or Ek1Formu.objects.filter(basvuru_id=is_.basvuru_id).exists()
        ):
            _aktif_deneme(is_).update(
                durum=DenetimIsi.Durum.IPTAL, alinma_zamani=None, guncelleme=timezone.now()
            )
            is_.durum = DenetimIsi.Durum.IPTAL
            return
        istemci = _istemciyi_olustur()
        with is_.belge.dosya.open("rb") as pdf:
            denetim = belge_denetle(
                pdf=pdf.read(),
                belge_kimligi=str(is_.belge_id),
                yukleme_tarihi=timezone.localdate(is_.belge.yukleme_zamani),
                istemci=istemci,
                bugun=timezone.localdate(),
                donem_staji=is_.basvuru.donem_staji,
                ilk_gonderim=is_.basvuru.ilk_gonderim_gunu(is_.basvuru.baslangic_tarihi),
                staj_gunleri=(
                    None if is_.basvuru.staj_gunleri is None else tuple(is_.basvuru.staj_gunleri)
                ),
            )
        _sonucu_kaydet(is_, denetim)
    except Exception as hata:
        if isinstance(hata, GuvenlikHatasi) or is_.deneme_sayisi >= _DENEME_SINIRI:
            durum = DenetimIsi.Durum.HATA
        else:
            durum = DenetimIsi.Durum.BEKLIYOR
        hata_metni = type(hata).__name__
        if isinstance(hata, (GuvenlikHatasi, ModelCagrisiHatasi)):
            hata_metni += f": {hata}"
        if _aktif_deneme(is_).update(
            durum=durum, hata_metni=hata_metni, alinma_zamani=None, guncelleme=timezone.now()
        ):
            is_.durum = durum
