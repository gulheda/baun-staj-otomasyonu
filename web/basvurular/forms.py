from importlib.resources import files
from pathlib import Path

import yaml
from django import forms
from django.core.files.uploadedfile import UploadedFile
from django.utils import timezone

from staj_denetim.sonuc import Karar, KuralSonucu

from .ek1 import MADDE_ALANLARI, form_sonuclari
from .models import Basvuru, Belge, Ek1Formu

_PDF = (".pdf", b"%PDF-", 10)
_DOSYA_KURALLARI = {
    Belge.Tur.EK1_PDF: _PDF,
    Belge.Tur.EK1_IMZALI: _PDF,
    Belge.Tur.EK1_EXCEL: (".xlsx", b"PK", 5),
    Belge.Tur.EK2_PDF: _PDF,
}


class BasvuruFormu(forms.ModelForm):
    class Meta:
        model = Basvuru
        fields = ("staj_turu",)


class ModelBasvuruFormu(forms.ModelForm):
    firma_adi = forms.CharField(label="Firma adı", max_length=255)
    baslangic_tarihi = forms.DateField(
        label="Staj başlangıç tarihi",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    bitis_tarihi = forms.DateField(
        label="Staj bitiş tarihi",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )

    class Meta:
        model = Basvuru
        fields = ("staj_turu", "firma_adi", "baslangic_tarihi", "bitis_tarihi")


def _muhendislik_alanlari() -> list[tuple[str, str]]:
    kaynak = files("staj_denetim").joinpath("veri", "kabul_muhendislik_alanlari.yaml")
    return [(ad, ad) for ad in yaml.safe_load(kaynak.read_text(encoding="utf-8"))]


def _secim(etiket: str) -> forms.ChoiceField:
    return forms.ChoiceField(
        label=etiket,
        choices=(("E", "Evet"), ("H", "Hayır")),
        required=False,
        widget=forms.RadioSelect,
    )


class Ek1GirisFormu(forms.ModelForm):
    muhendis_alanlari = forms.MultipleChoiceField(
        label="Mühendislik alanları",
        choices=_muhendislik_alanlari,
        widget=forms.CheckboxSelectMultiple,
    )
    yurt_disi = _secim("Yurt dışı stajı mı?")
    cumartesi = _secim("Cumartesi çalışılıyor mu?")
    ucret = _secim("Ücret alıyor musunuz?")

    class Meta:
        model = Ek1Formu
        exclude = ("basvuru",)
        widgets = {
            "tc_kimlik": forms.TextInput(attrs={"autocomplete": "off"}),
            "baslangic": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "bitis": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }
        help_texts = {"uyruk": "99 ile başlayan kimlik numaralarında zorunludur."}

    def denetle(self) -> list[KuralSonucu]:
        """Belge üretimini ve gönderimi engelleyen kural sonuçlarını forma ekle."""
        maddeler = form_sonuclari(self.instance, timezone.localdate())
        for madde in maddeler:
            if madde.madde not in MADDE_ALANLARI:
                continue
            if madde.karar == Karar.YANLIS:
                for alan in MADDE_ALANLARI[madde.madde]:
                    self.add_error(alan, f"Madde {madde.madde} — {madde.gerekce}")
            elif madde.karar == Karar.BELIRSIZ:
                self.add_error(None, f"Madde {madde.madde} — {madde.gerekce} Bölüme bildirin.")
        return maddeler


class BelgeFormu(forms.Form):
    tur = forms.ChoiceField(label="Belge türü", choices=Belge.Tur.choices)
    dosya = forms.FileField(label="Dosya", max_length=255)

    def __init__(self, *args: object, model_akisi: bool = False, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        turler = (
            (Belge.Tur.EK1_PDF, Belge.Tur.EK1_EXCEL, Belge.Tur.EK2_PDF)
            if model_akisi
            else (Belge.Tur.EK1_IMZALI, Belge.Tur.EK2_PDF)
        )
        self.fields["tur"].choices = [(tur, tur.label) for tur in turler]

    def clean(self) -> dict[str, object]:
        alanlar = super().clean()
        tur: str | None = alanlar.get("tur")
        dosya: UploadedFile | None = alanlar.get("dosya")
        if tur is None or dosya is None:
            return alanlar

        uzanti, imza, sinir_mb = _DOSYA_KURALLARI[tur]
        etiket = Belge.Tur(tur).label
        if Path(dosya.name).suffix.lower() != uzanti:
            self.add_error("dosya", f"{etiket} için {uzanti} uzantılı dosya yükleyin.")
        elif dosya.size > sinir_mb * 1024 * 1024:
            self.add_error("dosya", f"{etiket} dosyası en fazla {sinir_mb} MB olabilir.")
        else:
            dosya_imzasi = dosya.read(len(imza))
            dosya.seek(0)
            if dosya_imzasi != imza:
                self.add_error("dosya", f"Dosyanın içeriği {uzanti} biçimiyle uyuşmuyor.")
        return alanlar


class GonderimFormu(forms.Form):
    aydinlatma_okundu = forms.BooleanField(
        label="Aydınlatma metnini okudum",
        error_messages={"required": "Aydınlatma metnini okuduğunuzu işaretleyin."},
    )


class ItirazFormu(forms.Form):
    metin = forms.CharField(label="İtiraz açıklaması", max_length=500)
