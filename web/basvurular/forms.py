import re
from importlib.resources import files
from pathlib import Path

import yaml
from django import forms
from django.conf import settings
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm, SetPasswordForm
from django.core.files.uploadedfile import UploadedFile
from django.forms.boundfield import BoundWidget
from django.utils import timezone
from pypdfium2 import PdfiumError

from staj_denetim.ek2 import (
    ek2_gerekli,
    iban_hatasi,
    sgk_sicil_hatasi,
    sgk_sicil_temizle,
    vergi_no_hatasi,
)
from staj_denetim.kurallar.tarihler import GUN_ADLARI, sure_eksikleri
from staj_denetim.sonuc import Karar, KuralSonucu
from staj_denetim.takvim import yaz_basvuru_penceresi

from .belgeler import pdf_sayfa_sayisi
from .ek1 import MADDE_ALANLARI, form_sonuclari
from .models import (
    Basvuru,
    Belge,
    Ek1Formu,
    Ek2Formu,
    GonderimPaketi,
    HocaKontrolu,
    Kullanici,
    Talep,
)

_PDF = (".pdf", b"%PDF-", 10)
_DOSYA_KURALLARI = {
    Belge.Tur.EK1_PDF: _PDF,
    Belge.Tur.EK1_IMZALI: _PDF,
    Belge.Tur.EK1_EXCEL: (".xlsx", b"PK", 5),
    Belge.Tur.EK2_PDF: _PDF,
    Belge.Tur.KABUL_BELGESI: _PDF,
    Belge.Tur.DEFTER: _PDF,
    Belge.Tur.DERS_PROGRAMI: _PDF,
    Belge.Tur.TALEP_BELGESI: _PDF,
    Belge.Tur.SAGLIK_RAPORU: _PDF,
}


def _dosya_denetle(tur: str, dosya: UploadedFile) -> UploadedFile:
    uzanti, imza, sinir_mb = _DOSYA_KURALLARI[tur]
    etiket = Belge.Tur(tur).label
    if Path(dosya.name).suffix.lower() != uzanti:
        raise forms.ValidationError(f"{etiket} için {uzanti} uzantılı dosya yükleyin.")
    if dosya.size > sinir_mb * 1024 * 1024:
        raise forms.ValidationError(f"{etiket} dosyası en fazla {sinir_mb} MB olabilir.")
    dosya_imzasi = dosya.read(len(imza))
    dosya.seek(0)
    if dosya_imzasi != imza:
        raise forms.ValidationError(f"Dosyanın içeriği {uzanti} biçimiyle uyuşmuyor.")
    return dosya


def _ogrenci_no_alani() -> forms.RegexField:
    return forms.RegexField(
        r"^[0-9]{6,12}$",
        label="Öğrenci numarası",
        error_messages={"invalid": "Öğrenci numarası 6–12 rakam olmalıdır."},
        widget=forms.TextInput(attrs={"inputmode": "numeric"}),
    )


class GirisFormu(AuthenticationForm):
    """W-41 UX4: üyelikteki gibi "şifre" (Django'nun çevirisi "parola" der)."""

    error_messages = AuthenticationForm.error_messages | {
        "invalid_login": "E-posta adresi ya da şifre yanlış.",
    }

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.fields["password"].label = "Şifre"


class YeniSifreFormu(SetPasswordForm):
    error_messages = {"password_mismatch": "Şifreler aynı değil."}

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.fields["new_password1"].label = "Yeni şifre"
        self.fields["new_password2"].label = "Yeni şifre (tekrar)"


class TanitimGirisFormu(forms.Form):
    ogrenci_no = _ogrenci_no_alani()


class UyeOlFormu(forms.Form):
    """W-40: öğrencinin kendi hesabı. Rol ve yetki alanı yoktur; görünüm hep OGRENCI açar."""

    ad_soyad = forms.CharField(
        label="Ad soyad", max_length=150, widget=forms.TextInput(attrs={"autocomplete": "name"})
    )
    ogrenci_no = _ogrenci_no_alani()
    email = forms.EmailField(
        label="Okul e-posta adresi",
        max_length=254,
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
    )
    sifre = forms.CharField(
        label="Şifre", strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    sifre_tekrar = forms.CharField(
        label="Şifre (tekrar)", strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    aydinlatma_okundu = forms.BooleanField(
        label="Aydınlatma metnini okudum",
        error_messages={"required": "Aydınlatma metnini okuduğunuzu işaretleyin."},
    )

    def clean_ad_soyad(self) -> str:
        ad_soyad = " ".join(self.cleaned_data["ad_soyad"].split())
        if " " not in ad_soyad:
            raise forms.ValidationError("Adını ve soyadını yaz.")
        return ad_soyad

    def clean_email(self) -> str:
        email = Kullanici.objects.normalize_email(self.cleaned_data["email"])
        if email.rpartition("@")[2] not in settings.OGRENCI_EPOSTA_ALAN_ADLARI:
            alanlar = ", ".join(f"@{alan}" for alan in settings.OGRENCI_EPOSTA_ALAN_ADLARI)
            raise forms.ValidationError(f"Okul e-posta adresini kullan ({alanlar}).")
        return email

    def clean_ogrenci_no(self) -> str:
        numara = self.cleaned_data["ogrenci_no"]
        # K5: adres numaradan oluşuyorsa numara adresinkiyle aynı olmalı; başkasının
        # numarasını alıp onun kaydını engellemek zorlaşır.
        yerel = self.data.get("email", "").strip().rpartition("@")[0]
        if yerel.isascii() and yerel.isdigit() and yerel != numara:
            raise forms.ValidationError("Öğrenci numarası e-posta adresindekiyle aynı olmalı.")
        return numara

    def clean(self) -> dict[str, object]:
        alanlar = super().clean()
        sifre, tekrar = alanlar.get("sifre"), alanlar.get("sifre_tekrar")
        if sifre and tekrar and sifre != tekrar:
            self.add_error("sifre_tekrar", "Şifreler aynı değil.")
        elif sifre:
            ad, _, soyad = (alanlar.get("ad_soyad") or "").rpartition(" ")
            aday = Kullanici(
                email=alanlar.get("email") or "", first_name=ad, last_name=soyad,
                ogrenci_no=alanlar.get("ogrenci_no") or "",
            )
            try:
                password_validation.validate_password(sifre, aday)
            except forms.ValidationError as hata:
                self.add_error("sifre", hata)
        return alanlar


# shortcut: eski PDF yükleme (model) akışında staj günleri alınmaz; dönem stajı yalnız web
# formuyla (EK-1A) yapılır. Model akışına dönem stajı gerekirse EK-1A alan çıkarımı eklenmeli.
_MODEL_AKISI_STAJ_TURLERI = [
    (deger, etiket) for deger, etiket in Basvuru.StajTuru.choices
    if deger != Basvuru.StajTuru.DONEM
]


def _eski_staj1_temizle(form: forms.ModelForm, alanlar: dict[str, object]) -> dict[str, object]:
    """K-38: eski Staj I beyanı yalnız Yaz stajı 2'de; beyan düşünce komisyonun günü de düşer."""
    if alanlar.get("staj_turu") != Basvuru.StajTuru.ZORUNLU_2:
        alanlar["eski_staj1"] = False
    if not alanlar.get("eski_staj1"):
        form.instance.eski_staj1_gun = None
    return alanlar


class BasvuruFormu(forms.ModelForm):
    staj_turu = forms.ChoiceField(
        label="Staj türü",
        choices=Basvuru.StajTuru.choices,
        help_text="Dönem stajı yarıyıl içinde, haftada en az 3 gün yapılır (EK-1A).",
    )

    class Meta:
        model = Basvuru
        fields = ("staj_turu", "yalniz_staj_kaldi", "eski_staj1")
        help_texts = {
            "yalniz_staj_kaldi": "Transkriptini yüklersin; staj yaz ve dönem takvimine bağlı olmaz."
        }

    def clean(self) -> dict[str, object]:
        return _eski_staj1_temizle(self, super().clean())


DEVLET_KATKISI_SORUSU = "İşyeri ücretin bir kısmını devletten (İşsizlik Fonu) isteyecek mi?"


def _ek2_sorulari_eksik(form: forms.Form, alanlar: dict[str, object]) -> None:
    """K-38: ücretli stajda kamu sorusu, kamu dışıysa devlet katkısı sorusu yanıtlanmalı."""
    if alanlar.get("ucret") != "E":
        return
    if not alanlar.get("kamu_kurumu"):
        form.add_error("kamu_kurumu", "Ücretli stajda bunu yanıtlayın.")
    elif alanlar["kamu_kurumu"] == "H" and not alanlar.get("devlet_katkisi"):
        form.add_error("devlet_katkisi", "Ücretli stajda bunu yanıtlayın.")


def _secim(etiket: str) -> forms.ChoiceField:
    return forms.ChoiceField(
        label=etiket,
        choices=(("E", "Evet"), ("H", "Hayır")),
        required=False,
        widget=forms.RadioSelect,
    )


class ModelBasvuruFormu(forms.ModelForm):
    staj_turu = forms.ChoiceField(label="Staj türü", choices=_MODEL_AKISI_STAJ_TURLERI)
    firma_adi = forms.CharField(label="Firma adı", max_length=255)
    baslangic_tarihi = forms.DateField(
        label="Staj başlangıç tarihi",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    bitis_tarihi = forms.DateField(
        label="Staj bitiş tarihi",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )

    # Eski PDF akışında EK-1 web formu yok: EK-2 kararı (K-38) burada sorulur, başvuruda saklanır.
    ucret = _secim("Ücret alıyor musunuz?")
    kamu_kurumu = _secim("Kamu kurumu mu?")
    devlet_katkisi = _secim(DEVLET_KATKISI_SORUSU)

    class Meta:
        model = Basvuru
        fields = ("staj_turu", "eski_staj1", "firma_adi", "baslangic_tarihi", "bitis_tarihi")

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        if self.instance.ek2_gerekli:
            self.initial |= {"ucret": "E", "kamu_kurumu": "H", "devlet_katkisi": "E"}

    def clean(self) -> dict[str, object]:
        alanlar = _eski_staj1_temizle(self, super().clean())
        _ek2_sorulari_eksik(self, alanlar)
        return alanlar

    def save(self, commit: bool = True) -> Basvuru:
        veri = self.cleaned_data
        self.instance.ek2_gerekli = ek2_gerekli(
            veri.get("kamu_kurumu", ""), veri.get("ucret", ""), veri.get("devlet_katkisi", "")
        )
        return super().save(commit)


def _muhendislik_alanlari() -> list[tuple[str, str]]:
    kaynak = files("staj_denetim").joinpath("veri", "kabul_muhendislik_alanlari.yaml")
    return [(ad, ad) for ad in yaml.safe_load(kaynak.read_text(encoding="utf-8"))]


class Ek1GirisFormu(forms.ModelForm):
    muhendis_alanlari = forms.MultipleChoiceField(
        label="Mühendislik alanları",
        choices=_muhendislik_alanlari,
        widget=forms.CheckboxSelectMultiple,
    )
    yurt_disi = _secim("Yurt dışı stajı mı?")
    cumartesi = _secim("Cumartesi çalışılıyor mu?")
    ucret = _secim("Ücret alıyor musunuz?")
    kamu_kurumu = _secim("Kamu kurumu mu?")
    devlet_katkisi = _secim(DEVLET_KATKISI_SORUSU)
    staj_gunleri = forms.TypedMultipleChoiceField(
        label="Staj günleri",
        choices=list(enumerate(GUN_ADLARI)),
        coerce=int,
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text="En az 3 gün; yalnız işaretli günler sayılır.",
    )
    # Ekrandaki gruplar: öğrenci, staj yeri, tarihler, yetkili.
    field_order = (
        "ogrenci_no", "ad_soyad", "tc_kimlik", "uyruk", "eposta", "telefon",
        "firma_adi", "faaliyet_alani", "firma_telefonu", "firma_epostasi", "calisan_sayisi",
        "muhendis_sayisi", "muhendis_alanlari", "yurt_disi", "ucret", "kamu_kurumu",
        "devlet_katkisi", "baslangic", "bitis", "baslangic_gerekcesi", "staj_gunleri",
        "cumartesi", "ders_yok_beyani",
    )

    class Meta:
        model = Ek1Formu
        exclude = ("basvuru",)
        labels = {
            "ogrenci_no": "Öğrenci no", "ad_soyad": "Ad soyad", "tc_kimlik": "T.C. kimlik no",
            "eposta": "E-posta", "telefon": "Telefon", "firma_adi": "Firma adı",
            "faaliyet_alani": "Faaliyet alanı", "firma_telefonu": "Telefon",
            "firma_epostasi": "E-posta", "calisan_sayisi": "Çalışan", "muhendis_sayisi": "Mühendis",
            "baslangic": "Başlangıç", "bitis": "Bitiş",
            "baslangic_gerekcesi": "Pazartesi dışı başlangıç gerekçesi",
            "yetkili_ad_soyad": "Ad soyad",
            "yetkili_unvan": "Unvan", "yetkili_eposta": "E-posta", "yetkili_telefon": "Telefon",
        }
        widgets = {
            "tc_kimlik": forms.TextInput(attrs={"autocomplete": "off"}),
            "baslangic": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "bitis": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }
        help_texts = {"uyruk": "99 ile başlayan kimlik numarasında zorunlu."}

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        if self.instance.basvuru.donem_staji:
            self.fields["staj_gunleri"].required = True
            self.fields["staj_gunleri"].error_messages["required"] = (
                "Dönem stajında haftada en az 3 gün işaretleyin."
            )
            self.fields["ders_yok_beyani"].required = True
            self.fields["ders_yok_beyani"].error_messages["required"] = (
                "Dönem stajında bu beyanı işaretlemeniz gerekir."
            )
        else:
            del self.fields["staj_gunleri"], self.fields["ders_yok_beyani"]

    def clean(self) -> dict[str, object]:
        alanlar = super().clean()
        gunler = alanlar.get("staj_gunleri")
        # EK-1A kendisiyle çelişmesin: Cumartesi kutusu ile "Cumartesi çalışılıyor mu?" aynı olmalı.
        if gunler and (alanlar.get("cumartesi") == "E") != (5 in gunler):
            self.add_error(
                "cumartesi",
                "Staj günlerinde Cumartesi işaretliyse Evet, işaretli değilse Hayır seçin.",
            )
        _ek2_sorulari_eksik(self, alanlar)
        # K-38: staj pazartesi başlar; başka günse kısa gerekçe komisyona gider.
        baslangic = alanlar.get("baslangic")
        if baslangic and baslangic.weekday() == 0:
            alanlar["baslangic_gerekcesi"] = ""
        elif baslangic and not alanlar.get("baslangic_gerekcesi", "").strip():
            self.add_error("baslangic_gerekcesi", "Başlangıç pazartesi değil; kısa gerekçe yazın.")
        return alanlar

    def clean_staj_gunleri(self) -> list[int]:
        gunler = sorted(set(self.cleaned_data["staj_gunleri"]))
        if len(gunler) < 3:
            raise forms.ValidationError("Dönem stajında haftada en az 3 gün işaretleyin.")
        return gunler

    def denetle(self) -> list[KuralSonucu]:
        """Belge üretimini ve gönderimi engelleyen kural sonuçlarını forma ekle."""
        maddeler = form_sonuclari(self.instance, timezone.localdate())
        for madde in maddeler:
            if madde.madde not in MADDE_ALANLARI:
                continue
            if madde.karar == Karar.YANLIS:
                for alan in MADDE_ALANLARI[madde.madde]:
                    self.add_error(alan, f"Madde {madde.madde} — {madde.gerekce}")
            elif madde.karar == Karar.BELIRSIZ and not madde.kanit.get("takvim_eksik"):
                # Y1: yayımlanmamış takvim başvuruyu engellemez; komisyon maddede görür.
                self.add_error(None, f"Madde {madde.madde} — {madde.gerekce} Bölüme bildirin.")
        baslangic = self.instance.baslangic
        if self.instance.basvuru.donem_staji and baslangic:
            # K-30, K-34: süre ilk gönderime göre; hiç gönderilmediyse veya başlangıç
            # değiştiyse bugüne göre. Yaz stajında süreyi komisyon denetler.
            ilk = self.instance.basvuru.ilk_gonderim_gunu(baslangic)
            gun = ilk or timezone.localdate()
            if eksikler := sure_eksikleri(gun, baslangic, donem_staji=True):
                self.add_error("baslangic", f"Madde 21 — {' '.join(eksikler)}")
        basvuru = self.instance.basvuru
        if baslangic and not basvuru.donem_staji and not basvuru.yalniz_staj_kaldi:
            # K-39 eki: yaz başvurusu takvimdeki son günden sonra gönderilemez. İlk gönderim
            # günü sayılır (düzeltme turu engellenmez); son gün girilmemişse engel yok.
            try:
                _, kapanis = yaz_basvuru_penceresi(baslangic.year)
            except KeyError:
                kapanis = None
            ilk = (
                basvuru.history.filter(history_change_reason="TASLAK → ON_KONTROLDE")
                .values_list("history_date", flat=True)
                .last()
            )
            gun = timezone.localdate(ilk) if ilk else timezone.localdate()
            if kapanis is not None and gun > kapanis:
                self.add_error(
                    None, f"{baslangic.year} yaz stajı başvuruları {kapanis:%d.%m.%Y} günü kapandı."
                )
        return maddeler


class Ek2GirisFormu(forms.ModelForm):
    # Boşluk ve ayraçlı yazım kabul edilir; temizlendikten sonra uzunluk denetlenir.
    vergi_no = forms.CharField(
        label="Vergi no", max_length=20, widget=forms.TextInput(attrs={"inputmode": "numeric"})
    )
    sgk_sicil_no = forms.CharField(
        label="SGK işyeri sicil no", max_length=40,
        widget=forms.TextInput(attrs={"inputmode": "numeric"}),
    )
    iban = forms.CharField(label="IBAN", max_length=40)
    field_order = ("dogum_tarihi", "vergi_no")

    class Meta:
        model = Ek2Formu
        exclude = ("basvuru",)
        labels = {
            "dogum_tarihi": "Doğum tarihi", "vergi_dairesi": "Vergi dairesi",
            "firma_adresi": "Adres", "banka": "Banka", "sube": "Şube",
            "aylik_ucret": "Aylık ücret (TL)",
        }
        widgets = {
            "aylik_ucret": forms.NumberInput(attrs={"inputmode": "decimal", "step": "0.01"}),
            "dogum_tarihi": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }

    def clean_vergi_no(self) -> str:
        no = re.sub(r"\s", "", self.cleaned_data["vergi_no"])
        if hata := vergi_no_hatasi(no):
            raise forms.ValidationError(hata)
        return no

    def clean_sgk_sicil_no(self) -> str:
        no = sgk_sicil_temizle(self.cleaned_data["sgk_sicil_no"])
        if hata := sgk_sicil_hatasi(no):
            raise forms.ValidationError(hata)
        return no

    def clean_iban(self) -> str:
        iban = re.sub(r"\s", "", self.cleaned_data["iban"]).upper()
        if hata := iban_hatasi(iban):
            raise forms.ValidationError(hata)
        return iban


class BelgeFormu(forms.Form):
    tur = forms.ChoiceField(label="Belge türü", choices=Belge.Tur.choices)
    dosya = forms.FileField(label="Dosya", max_length=255)

    def __init__(
        self, *args: object, model_akisi: bool = False, donem: bool = False, **kwargs: object
    ) -> None:
        super().__init__(*args, **kwargs)
        turler = (
            (Belge.Tur.EK1_PDF, Belge.Tur.EK1_EXCEL, Belge.Tur.EK2_PDF)
            if model_akisi
            else (Belge.Tur.EK1_IMZALI, Belge.Tur.EK2_PDF)
        )
        if donem:
            turler += (Belge.Tur.DERS_PROGRAMI,)
        self.fields["tur"].choices = [(tur, tur.label) for tur in turler]

    def clean(self) -> dict[str, object]:
        alanlar = super().clean()
        tur: str | None = alanlar.get("tur")
        dosya: UploadedFile | None = alanlar.get("dosya")
        if tur is not None and dosya is not None:
            try:
                _dosya_denetle(tur, dosya)
            except forms.ValidationError as hata:
                self.add_error("dosya", hata)
        return alanlar


class KabulBelgesiFormu(forms.Form):
    dosya = forms.FileField(
        label="Kabul belgesi (PDF)",
        max_length=255,
        widget=forms.ClearableFileInput(attrs={"accept": ".pdf,application/pdf"}),
    )

    def clean_dosya(self) -> UploadedFile:
        return _dosya_denetle(Belge.Tur.KABUL_BELGESI, self.cleaned_data["dosya"])


class DefterYuklemeFormu(forms.Form):
    dosya = forms.FileField(
        label="Staj defteri (PDF)",
        max_length=255,
        widget=forms.ClearableFileInput(attrs={"accept": ".pdf,application/pdf"}),
    )

    def clean_dosya(self) -> UploadedFile:
        dosya = _dosya_denetle(Belge.Tur.DEFTER, self.cleaned_data["dosya"])
        try:
            sayfa_sayisi = pdf_sayfa_sayisi(dosya.read())
        except PdfiumError as hata:
            raise forms.ValidationError("Staj defteri PDF'i açılamadı.") from hata
        finally:
            dosya.seek(0)
        if not sayfa_sayisi:
            raise forms.ValidationError("Staj defteri PDF'i en az bir sayfa içermelidir.")
        if sayfa_sayisi > settings.DEFTER_AZAMI_SAYFA:
            raise forms.ValidationError(
                f"Staj defteri PDF'i en fazla {settings.DEFTER_AZAMI_SAYFA} sayfa olabilir."
            )
        return dosya


def _pdf_alani(etiket: str, *, required: bool = True) -> forms.FileField:
    return forms.FileField(
        label=etiket, max_length=255, required=required,
        widget=forms.ClearableFileInput(attrs={"accept": ".pdf,application/pdf"}),
    )


class TalepFormu(forms.Form):
    tur = forms.ChoiceField(
        label="Talep",
        choices=[(t, t.label) for t in (Talep.Tur.TARIH, Talep.Tur.ISYERI, Talep.Tur.IPTAL)],
        widget=forms.RadioSelect,
    )
    gerekce = forms.CharField(
        label="Gerekçe", max_length=1000, widget=forms.Textarea(attrs={"rows": 4})
    )
    dosya = _pdf_alani("Belge (isteğe bağlı, PDF)", required=False)

    def clean_dosya(self) -> UploadedFile | None:
        dosya = self.cleaned_data["dosya"]
        return dosya and _dosya_denetle(Belge.Tur.TALEP_BELGESI, dosya)


class RaporFormu(forms.Form):
    rapor_baslangic = forms.DateField(
        label="Rapor başlangıcı", widget=forms.DateInput(attrs={"type": "date"})
    )
    rapor_bitis = forms.DateField(
        label="Rapor bitişi", widget=forms.DateInput(attrs={"type": "date"})
    )
    dosya = _pdf_alani("Rapor (PDF)")

    def __init__(self, *args: object, basvuru: Basvuru, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.basvuru = basvuru

    def clean_dosya(self) -> UploadedFile:
        return _dosya_denetle(Belge.Tur.SAGLIK_RAPORU, self.cleaned_data["dosya"])

    def clean(self) -> dict[str, object]:
        alanlar = super().clean()
        bas, bit = alanlar.get("rapor_baslangic"), alanlar.get("rapor_bitis")
        if bas and bit:
            ilk, son = self.basvuru.baslangic_tarihi, self.basvuru.bitis_tarihi
            if bit < bas:
                self.add_error("rapor_bitis", "Bitiş başlangıçtan önce olamaz.")
            elif ilk and son and (bit < ilk or bas > son):
                self.add_error("rapor_baslangic", "Rapor staj tarihleriyle çakışmıyor.")
        return alanlar


class TalepKararFormu(forms.Form):
    karar_notu = forms.CharField(
        label="Not (isteğe bağlı)", max_length=1000, required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )


class KapatmaFormu(forms.Form):
    """K-39: komisyon yarıda kalan başvuruyu gerekçeyle kapatır; gerekçe öğrenciye gider."""

    gerekce = forms.CharField(
        label="Gerekçe", max_length=1000, widget=forms.Textarea(attrs={"rows": 3})
    )


class EskiStajFormu(forms.ModelForm):
    class Meta:
        model = Basvuru
        fields = ("eski_staj1_gun",)
        labels = {"eski_staj1_gun": "Kabul edilen gün"}
        widgets = {"eski_staj1_gun": forms.NumberInput(attrs={"min": 0, "max": 20})}

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.fields["eski_staj1_gun"].required = True


class DefterDuzeltmeFormu(forms.Form):
    sayfalar = forms.TypedMultipleChoiceField(
        coerce=int,
        widget=forms.CheckboxSelectMultiple,
        error_messages={
            "required": "Düzeltme için en az bir sayfa işaretleyin.",
            "invalid_choice": "Yalnız defterde bulunan sayfaları işaretleyebilirsiniz.",
        },
    )

    def __init__(self, *args: object, sayfa_sayisi: int, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.fields["sayfalar"].choices = [
            (no, "Düzeltme gerekli") for no in range(1, sayfa_sayisi + 1)
        ]
        for no in range(1, sayfa_sayisi + 1):
            self.fields[f"not_{no}"] = forms.CharField(
                label=f"{no}. sayfa notu", required=False, widget=forms.Textarea(attrs={"rows": 3})
            )

    def sayfa_alanlari(self) -> list[tuple[int, BoundWidget, forms.BoundField]]:
        return [
            (no, kutu, self[f"not_{no}"])
            for no, kutu in enumerate(self["sayfalar"], start=1)
        ]


class BuroFiltreFormu(forms.Form):
    staj_turu = forms.ChoiceField(
        label="Staj türü", choices=(("", "Tümü"), *Basvuru.StajTuru.choices), required=False
    )
    baslangic_tarihi = forms.DateField(
        label="Başlangıç tarihi",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        required=False,
    )


class BuroSecimFormu(forms.Form):
    basvurular = forms.ModelMultipleChoiceField(
        queryset=Basvuru.objects.none(),
        error_messages={
            "required": "En az bir başvuru seçin.",
            "invalid_choice": "Seçilen başvuruların hepsi onaylanmış olmalıdır.",
        },
    )


class AktarimSecimFormu(forms.Form):
    basvurular = forms.ModelMultipleChoiceField(
        queryset=Basvuru.objects.none(),
        error_messages={
            "required": "En az bir başvuru seçin.",
            "invalid_choice": "Seçilen başvuruların hepsi tamamlanmış olmalıdır.",
        },
    )


class AktarimPaketiFormu(forms.Form):
    paket = forms.ModelChoiceField(
        queryset=GonderimPaketi.objects.filter(tur=GonderimPaketi.Tur.AKTARIM),
        error_messages={
            "required": "Bir aktarım paketi seçin.",
            "invalid_choice": "Geçerli bir aktarım paketi seçin.",
        },
    )


class GonderimFormu(forms.Form):
    aydinlatma_okundu = forms.BooleanField(
        label="Aydınlatma metnini okudum",
        error_messages={"required": "Aydınlatma metnini okuduğunuzu işaretleyin."},
    )


class ItirazFormu(forms.Form):
    metin = forms.CharField(label="İtiraz açıklaması", max_length=500)


class KomisyonFiltreFormu(forms.Form):
    durum = forms.ChoiceField(
        label="Durum",
        choices=(("", "Tümü"), *Basvuru.Durum.choices),
        initial=Basvuru.Durum.INCELEMEDE,
        required=False,
    )
    arama = forms.CharField(label="Öğrenci adı veya numarası", required=False)
    staj_turu = forms.ChoiceField(
        label="Staj türü", choices=(("", "Tümü"), *Basvuru.StajTuru.choices), required=False
    )
    gonderim_tarihi = forms.DateField(
        label="Gönderim tarihi",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        required=False,
    )
    siralama = forms.ChoiceField(
        label="Sıralama",
        choices=(("yeni", "En yeni gönderim"), ("eski", "En eski gönderim")),
        initial="yeni",
        required=False,
    )


class HocaKontrolFormu(forms.ModelForm):
    KISA_ADLAR = HocaKontrolu.KISA_ADLAR
    surum = forms.CharField(widget=forms.HiddenInput)
    duzeltme_notu = forms.CharField(
        label="Düzeltme notu",
        help_text="Düzeltme istemek ya da reddetmek için en az 10 karakter yazın.",
        widget=forms.Textarea(attrs={"rows": 3}),
        required=False,
    )

    class Meta:
        model = HocaKontrolu
        fields = (
            *HocaKontrolu.MADDELER, *HocaKontrolu.DONEM_MADDELERI, *HocaKontrolu.EK2_MADDELERI,
            "not_metni",
        )
        widgets = {
            alan: forms.RadioSelect
            for alan in (
                *HocaKontrolu.MADDELER, *HocaKontrolu.DONEM_MADDELERI, *HocaKontrolu.EK2_MADDELERI
            )
        } | {
            "not_metni": forms.Textarea(attrs={"rows": 2}),
        }
        help_texts = {
            "onay_tarihi": (
                "Onay tarihi yükleme tarihinden sonra olamaz. İmzalı nüsha staj başlangıcından "
                "en az 10 gün önce yüklenmiş olmalı."
            ),
            "ders_gunleri": (
                "Sistem ders programını bilmez; öğrenci çakışma olmadığını beyan etti. "
                "İşaretli günleri öğrencinin ders ve sınav programıyla karşılaştırın."
            ),
        }

    def __init__(
        self,
        *args: object,
        islem: str = "",
        belgeler_tam: bool = True,
        donem: bool = False,
        ek2: bool = False,
        **kwargs: object,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.islem = islem
        self.maddeler = [
            *HocaKontrolu.MADDELER,
            *(HocaKontrolu.DONEM_MADDELERI if donem else ()),
            *(HocaKontrolu.EK2_MADDELERI if ek2 else ()),
        ]
        # EK2_ENGELLER kapalıyken EK-2 satırları işaretlenebilir ama onayı engellemez.
        self.istege_bagli = set(self.maddeler) - set(HocaKontrolu.onay_icin(self.maddeler))
        for alan in (*HocaKontrolu.DONEM_MADDELERI, *HocaKontrolu.EK2_MADDELERI):
            if alan not in self.maddeler:
                del self.fields[alan]
        if donem:
            self.fields["onay_tarihi"].help_text += (
                " Dönem stajında başvuru, stajın başlayacağı aydan bir önceki ayın 10'una kadar "
                "(10 dahil) yapılmış olmalı."
            )
        if belgeler_tam:
            for alan in self.maddeler:
                self.fields[alan].choices = (("", "Seçilmedi"), *HocaKontrolu.Secim.choices)
        else:
            for alan in (*self.maddeler, "not_metni"):
                del self.fields[alan]

    def satirlar(self) -> list[tuple[object, str]]:
        return [(self[a], self.KISA_ADLAR[a]) for a in self.maddeler if a in self.fields]

    def clean(self) -> dict[str, object]:
        alanlar = super().clean()
        if self.islem in {"duzeltme_iste", "reddet"} and len(alanlar.get("duzeltme_notu", "")) < 10:
            self.add_error("duzeltme_notu", "Not en az 10 karakter olmalı.")
        zorunlu = HocaKontrolu.onay_icin(self.maddeler)
        if self.islem == "onayla" and any(
            alanlar.get(alan) != HocaKontrolu.Secim.UYGUN for alan in zorunlu
        ):
            sayi = {5: "beş", 6: "altı", 7: "yedi", 8: "sekiz"}[len(zorunlu)]
            self.add_error(None, f"Onaylamak için {sayi} kontrolün de uygun olması gerekir.")
        return alanlar
