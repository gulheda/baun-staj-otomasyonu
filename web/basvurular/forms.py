from pathlib import Path

from django import forms
from django.core.files.uploadedfile import UploadedFile

from .models import Basvuru, Belge

_PDF = (".pdf", b"%PDF-", 10)
_DOSYA_KURALLARI = {
    Belge.Tur.EK1_PDF: _PDF,
    Belge.Tur.EK1_EXCEL: (".xlsx", b"PK", 5),
    Belge.Tur.EK2_PDF: _PDF,
}


class BasvuruFormu(forms.ModelForm):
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


class BelgeFormu(forms.Form):
    tur = forms.ChoiceField(label="Belge türü", choices=Belge.Tur.choices)
    dosya = forms.FileField(label="Dosya", max_length=255)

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
