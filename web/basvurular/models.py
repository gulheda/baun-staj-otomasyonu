from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from datetime import date
from decimal import Decimal
from enum import Enum
from functools import partial
from pathlib import Path
from uuid import uuid4

from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser, Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, router, transaction
from django.dispatch import receiver
from django.utils import timezone
from django_fsm import (
    ConcurrentTransition,
    ConcurrentTransitionMixin,
    FSMField,
    TransitionNotAllowed,
    has_transition_perm,
    transition,
)
from simple_history.models import HistoricalRecords
from simple_history.signals import pre_create_historical_record

from staj_denetim.dogrulayicilar import eh_coz
from staj_denetim.sonuc import Karar
from staj_denetim.sonuc import KararTuru as MotorKararTuru
from staj_denetim.takvim import is_gunleri

# K-38: EK-2 staj bitince dekontla e-postayla gönderilir; başvuru onayını engellemez.
# True yapılırsa (eski K-35) imzalı EK-2 yüklenmeden başvuru gönderilemez ve onaylanamaz.
EK2_ENGELLER = False
STAJ_BURO_EPOSTA = "mfstaj@balikesir.edu.tr"


class KullaniciYoneticisi(BaseUserManager):
    use_in_migrations = True

    @classmethod
    def normalize_email(cls, email: str) -> str:
        return super().normalize_email(email).lower()

    def get_by_natural_key(self, email: str) -> Kullanici:
        return super().get_by_natural_key(self.normalize_email(email))

    async def aget_by_natural_key(self, email: str) -> Kullanici:
        return await super().aget_by_natural_key(self.normalize_email(email))

    def create_user(self, email: str, password: str | None = None, **alanlar: object) -> Kullanici:
        if not email or not email.strip():
            raise ValueError("E-posta adresi zorunludur.")
        kullanici = self.model(email=self.normalize_email(email), **alanlar)
        kullanici.set_password(password)
        kullanici.save(using=self._db)
        return kullanici

    def create_superuser(
        self, email: str, password: str | None = None, **alanlar: object
    ) -> Kullanici:
        alanlar.setdefault("is_staff", True)
        alanlar.setdefault("is_superuser", True)
        alanlar.setdefault("rol", Kullanici.Rol.YONETICI)
        if (
            alanlar["is_staff"] is not True
            or alanlar["is_superuser"] is not True
            or alanlar["rol"] != Kullanici.Rol.YONETICI
        ):
            raise ValueError("Üst kullanıcı yönetici rolünde ve admin yetkili olmalıdır.")
        return self.create_user(email, password, **alanlar)


class Kullanici(AbstractUser):
    class Rol(models.TextChoices):
        OGRENCI = "OGRENCI", "Öğrenci"
        KOMISYON = "KOMISYON", "Komisyon"
        YONETICI = "YONETICI", "Yönetici"

    KOMISYON_GRUBU = "Komisyon"

    username = None
    email = models.EmailField("e-posta adresi", unique=True)
    rol = models.CharField("rol", max_length=8, choices=Rol.choices, default=Rol.OGRENCI)
    ogrenci_no = models.CharField("öğrenci numarası", max_length=32, blank=True)
    bildirim_al = models.BooleanField("komisyon bildirimlerini al", default=True)
    # W-40: kendi üye olup e-postasını henüz doğrulamamış hesap. Yönetici eliyle kapatılan
    # hesaptan ayırır: yeniden kayıt yalnız bekleyen hesabı etkinleştirebilir.
    dogrulama_bekliyor = models.BooleanField("e-posta doğrulaması bekliyor", default=False)
    history = HistoricalRecords(excluded_fields=["password"])

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []
    objects = KullaniciYoneticisi()

    class Meta:
        verbose_name = "kullanıcı"
        verbose_name_plural = "kullanıcılar"

    def clean(self) -> None:
        super().clean()
        self.email = self.__class__.objects.normalize_email(self.email)

    def save(
        self,
        *,
        update_fields: Iterable[str] | None = None,
        using: str | None = None,
        **kwargs: object,
    ) -> None:
        self.email = self.__class__.objects.normalize_email(self.email)
        alanlar = None if update_fields is None else frozenset(update_fields)
        # W-40 (Ö5): bir kez etkinleşen hesap bir daha "doğrulama bekliyor" olamaz; yönetici
        # sonradan kapatsa da üye olma yolu yalnız hiç etkinleşmemiş bekleyen hesabı açar.
        if self.is_active and self.dogrulama_bekliyor:
            self.dogrulama_bekliyor = False
            if alanlar is not None:
                alanlar |= {"dogrulama_bekliyor"}
        if alanlar is not None and alanlar.isdisjoint({"rol", "is_staff"}):
            super().save(using=using, update_fields=alanlar, **kwargs)
            return

        veritabani = using or router.db_for_write(type(self), instance=self)
        with transaction.atomic(using=veritabani):
            rol = self.rol
            if alanlar is not None and "rol" not in alanlar:
                kullanicilar = type(self).objects.using(veritabani).select_for_update()
                rol = kullanicilar.values_list("rol", flat=True).get(pk=self.pk)
            if rol in {self.Rol.KOMISYON, self.Rol.OGRENCI}:
                self.is_staff = rol == self.Rol.KOMISYON
                if alanlar is not None:
                    alanlar |= {"is_staff"}
            super().save(using=veritabani, update_fields=alanlar, **kwargs)

            if rol == self.Rol.KOMISYON:
                grup = Group.objects.using(veritabani).get(name=self.KOMISYON_GRUBU)
                self.groups.add(grup)
            else:
                self.groups.remove(*self.groups.filter(name=self.KOMISYON_GRUBU))


class OtomatikIslem(Enum):
    ON_KONTROL = "Ön kontrol sistemi"
    IS_AKISI = "İş akışı sistemi"


type IslemYapan = Kullanici | OtomatikIslem


def _kendi_basvurusu(basvuru: Basvuru, yapan: IslemYapan) -> bool:
    return (
        isinstance(yapan, Kullanici)
        and yapan.is_active
        and yapan.pk is not None
        and yapan.rol == Kullanici.Rol.OGRENCI
        and yapan.pk == basvuru.ogrenci_id
    )


def _komisyon(_basvuru: Basvuru, yapan: IslemYapan) -> bool:
    return (
        isinstance(yapan, Kullanici)
        and yapan.is_active
        and yapan.pk is not None
        and yapan.rol == Kullanici.Rol.KOMISYON
    )


def _on_kontrol(_basvuru: Basvuru, yapan: IslemYapan) -> bool:
    return yapan is OtomatikIslem.ON_KONTROL


def _is_akisi(_basvuru: Basvuru, yapan: IslemYapan) -> bool:
    return yapan is OtomatikIslem.IS_AKISI


def _sade_ad(ad: str) -> str:
    # "İ".lower() birleşik nokta bırakır; casefold öncesi Türkçe büyük harfler düzeltilir.
    return " ".join(ad.replace("I", "ı").replace("İ", "i").casefold().split())


class BasvuruGecmisAlanlari(models.Model):
    islem_yapan_eposta = models.EmailField("işlemi yapanın e-postası", blank=True)

    class Meta:
        abstract = True


class Basvuru(ConcurrentTransitionMixin, models.Model):
    class StajTuru(models.TextChoices):
        # K-29: eski değerler korunur, yalnız etiketler değişti.
        ZORUNLU_1 = "ZORUNLU_1", "Yaz stajı 1"
        ZORUNLU_2 = "ZORUNLU_2", "Yaz stajı 2"
        DONEM = "DONEM", "Dönem stajı"

    class Durum(models.TextChoices):
        TASLAK = "TASLAK", "Taslak"
        ON_KONTROLDE = "ON_KONTROLDE", "Ön kontrolde"
        DUZELTME_BEKLIYOR = "DUZELTME_BEKLIYOR", "Düzeltme bekliyor"
        INCELEMEDE = "INCELEMEDE", "İncelemede"
        ONAYLANDI = "ONAYLANDI", "Onaylandı"
        BUROYA_GONDERILDI = "BUROYA_GONDERILDI", "Büroya gönderildi"
        KABUL_BELGESI_YUKLENDI = "KABUL_BELGESI_YUKLENDI", "Kabul belgesi yüklendi"
        STAJDA = "STAJDA", "Stajda"
        DEFTER_YUKLENDI = "DEFTER_YUKLENDI", "Defter yüklendi"
        DEFTER_DUZELTME = "DEFTER_DUZELTME", "Defter düzeltme bekliyor"
        SICIL_YUKLENDI = "SICIL_YUKLENDI", "Defter onaylandı, sicil fişi bekleniyor"
        TAMAMLANDI = "TAMAMLANDI", "Tamamlandı"
        AKTARILDI = "AKTARILDI", "Aktarıldı"
        # W-39: son durumlar; öğrenci başka işlem yapamaz, yeni başvuru açabilir.
        REDDEDILDI = "REDDEDILDI", "Reddedildi"
        IPTAL = "IPTAL", "İptal edildi"

    # Öğrencinin bu başvuruda hiçbir işlemi kalmaz.
    KAPALI_DURUMLAR = frozenset({Durum.TAMAMLANDI, Durum.AKTARILDI, Durum.REDDEDILDI, Durum.IPTAL})
    # K-38: onaydan stajın sonuna dek tarih/işyeri değişikliği ya da iptal istenebilir.
    TALEP_DURUMLARI = (
        Durum.ONAYLANDI, Durum.BUROYA_GONDERILDI, Durum.KABUL_BELGESI_YUKLENDI, Durum.STAJDA,
    )

    ogrenci = models.ForeignKey(
        Kullanici,
        on_delete=models.PROTECT,
        related_name="basvurular",
        limit_choices_to={"rol": Kullanici.Rol.OGRENCI},
        verbose_name="öğrenci",
    )
    staj_turu = models.CharField("staj türü", max_length=12, choices=StajTuru.choices)
    firma_adi = models.CharField("firma adı", max_length=255, blank=True)
    baslangic_tarihi = models.DateField("staj başlangıç tarihi", null=True, blank=True)
    bitis_tarihi = models.DateField("staj bitiş tarihi", null=True, blank=True)
    aydinlatma_okuma_zamani = models.DateTimeField(
        "aydınlatma metninin okunma zamanı", null=True, blank=True, editable=False
    )
    # EK-1 formundaki ücret, kamu kurumu ve devlet katkısı yanıtlarından hesaplanır (K-38).
    ek2_gerekli = models.BooleanField("EK-2 gerekli", default=False, editable=False)
    # K-39 eki: yalnız stajı kalmış öğrenci yaz/dönem pencerelerinden bağımsız başvurur;
    # transkript yükler, komisyon elle bakar.
    yalniz_staj_kaldi = models.BooleanField(
        "Bütün derslerimden geçtim, yalnız stajım kaldı", default=False
    )
    # K-38: Staj I'i sistemden önce yapıp kabul ettiren öğrencinin Yaz stajı 2 beyanı.
    eski_staj1 = models.BooleanField(
        "Staj I'i bu sistemden önce yaptım ve kabul edildi", default=False
    )
    eski_staj1_gun = models.PositiveSmallIntegerField(
        "Staj I'de kabul edilen gün", null=True, blank=True, validators=[MaxValueValidator(20)]
    )
    ret_gerekcesi = models.TextField("ret ya da kapatma gerekçesi", blank=True, editable=False)
    sicil_fisi_geldi_tarihi = models.DateTimeField(
        "sicil fişinin geldiği zaman", null=True, blank=True, editable=False
    )
    sicil_fisini_isaretleyen = models.ForeignKey(
        Kullanici, on_delete=models.PROTECT, related_name="+", null=True, blank=True,
        editable=False, verbose_name="sicil fişini işaretleyen",
    )
    durum = FSMField(
        "durum", max_length=24, choices=Durum.choices, default=Durum.TASLAK, protected=True
    )
    olusturma = models.DateTimeField("oluşturma", auto_now_add=True)
    guncelleme = models.DateTimeField("güncelleme", auto_now=True)
    history = HistoricalRecords(bases=(BasvuruGecmisAlanlari,), use_base_model_db=True)
    _gecis: tuple[IslemYapan, str, str, int, str] | None = None

    class Meta:
        verbose_name = "başvuru"
        verbose_name_plural = "başvurular"
        ordering = ("-olusturma", "-pk")

    def __str__(self) -> str:
        return f"Başvuru {self.pk} ({self.get_staj_turu_display()})"

    @property
    def evrak_no(self) -> str:
        """Yalnız gösterim: oluşturma yılı ve sıfır dolgulu kimlik (YYYY/NNNN)."""
        if not (self.pk and self.olusturma):
            return ""
        return f"{timezone.localtime(self.olusturma).year}/{self.pk:04d}"

    @property
    def ogrenci_adi(self) -> str:
        """W-41 (Ö2): dışa aktarım ve ekranlar hesaptaki adı kullanır; boşsa EK-1'deki."""
        ek1 = getattr(self, "ek1_formu", None)
        return self.ogrenci.get_full_name() or (ek1.ad_soyad if ek1 else "")

    @property
    def ogrenci_numarasi(self) -> str:
        """W-41 (Ö2): e-postayla doğrulanan hesap numarası; boşsa EK-1'deki."""
        ek1 = getattr(self, "ek1_formu", None)
        return self.ogrenci.ogrenci_no or (ek1.ogrenci_no if ek1 else "")

    @property
    def kimlik_farklari(self) -> list[str]:
        """EK-1'e yazılan ad ya da numara hesaptakinden farklıysa komisyona uyarı satırları."""
        ek1 = getattr(self, "ek1_formu", None)
        if ek1 is None:
            return []
        farklar = []
        hesap_no, form_no = self.ogrenci.ogrenci_no.strip(), ek1.ogrenci_no.strip()
        if hesap_no and form_no and hesap_no != form_no:
            farklar.append(f"Öğrenci numarası: EK-1'de {form_no}, hesapta {hesap_no}")
        hesap_ad, form_ad = self.ogrenci.get_full_name(), ek1.ad_soyad
        if hesap_ad and form_ad and _sade_ad(hesap_ad) != _sade_ad(form_ad):
            farklar.append(f"Ad soyad: EK-1'de {form_ad}, hesapta {hesap_ad}")
        return farklar

    @property
    def ogrenci_duzenleyebilir(self) -> bool:
        return self.durum in {self.Durum.TASLAK, self.Durum.DUZELTME_BEKLIYOR}

    @property
    def donem_staji(self) -> bool:
        return self.staj_turu == self.StajTuru.DONEM

    @property
    def ders_programi_gerekli(self) -> bool:
        """Dönem stajında ders programı; yalnız stajı kalmış beyanında transkript (aynı tür)."""
        return self.donem_staji or self.yalniz_staj_kaldi

    @property
    def form_adi(self) -> str:
        """Kâğıdın adı: dönem stajında EK-1A, yaz stajında EK-1."""
        return "EK-1A" if self.donem_staji else "EK-1"

    @property
    def staj_gunleri(self) -> list[int] | None:
        """Dönem stajında EK-1A'da işaretli hafta günleri (0=Pazartesi); yaz stajında None."""
        if not self.donem_staji:
            return None
        ek1 = getattr(self, "ek1_formu", None)
        return ek1.staj_gunleri if ek1 else []

    @property
    def cumartesi_sayilir(self) -> bool:
        """K-38: "işyeri cumartesi çalışıyor" beyanı yeterli; komisyon onayı gerekmez.
        Kural motoruyla (madde 26) aynı çözüm: eski kayıtlardaki "Evet" gibi yazımlar da sayılır."""
        ek1 = getattr(self, "ek1_formu", None)
        return bool(ek1) and eh_coz(ek1.cumartesi) is True

    def ilk_gonderim_gunu(self, baslangic: date | None) -> date | None:
        """K-34: başlangıç ilk gönderimdekiyle aynıysa o günü verir; yoksa None (bugün esas)."""
        ilk = (
            self.history.filter(history_change_reason="TASLAK → ON_KONTROLDE")
            .values_list("history_date", "baslangic_tarihi")
            .last()
        )
        return timezone.localdate(ilk[0]) if ilk and ilk[1] == baslangic else None

    @property
    def ek2_acik(self) -> bool:
        """Öğrenci EK-2 formunu doldurabilir mi (K-38: staj bitince gider, tamamlanana dek açık)."""
        if not self.ek2_gerekli or self.model_akisi:
            return False
        if EK2_ENGELLER:
            return self.ogrenci_duzenleyebilir
        return self.durum not in self.KAPALI_DURUMLAR

    @property
    def devlet_katkisi_sorulmadi(self) -> bool:
        """K-38 öncesi ücretli, kamu dışı başvuru: yanıtlanana kadar EK-2 gerekli sayılmaz."""
        ek1 = getattr(self, "ek1_formu", None)
        if ek1 is None or (ek1.ucret, ek1.kamu_kurumu, ek1.devlet_katkisi) != ("E", "H", ""):
            return False
        if EK2_ENGELLER:
            return self.ogrenci_duzenleyebilir
        return self.durum not in self.KAPALI_DURUMLAR

    def rapor_gunleri(self, bas: date, bit: date) -> set[date]:
        """Rapor aralığının staj tarihlerine denk gelen iş günleri; tarih eksikse boş."""
        ek1 = getattr(self, "ek1_formu", None)
        ilk = (ek1 and ek1.baslangic) or self.baslangic_tarihi
        son = (ek1 and ek1.bitis) or self.bitis_tarihi
        if not (ilk and son and bas and bit):
            return set()
        bas, bit = max(bas, ilk), min(bit, son)
        if bas > bit:
            return set()
        return set(is_gunleri(bas, bit, self.cumartesi_sayilir, staj_gunleri=self.staj_gunleri))

    @property
    def tamamlanacak_gun(self) -> int:
        """K-38: onaylı raporların staja denk gelen iş günleri; takvim kendiliğinden uzamaz."""
        gunler: set[date] = set()
        for bas, bit in self.talepler.filter(
            tur=Talep.Tur.RAPOR, durum=Talep.Durum.KABUL
        ).values_list("rapor_baslangic", "rapor_bitis"):
            gunler |= self.rapor_gunleri(bas, bit)
        return len(gunler)

    @property
    def model_akisi(self) -> bool:
        """Ayar değişse de kaydedilmiş web formu eski PDF akışına dönmez."""
        return settings.ON_KONTROL_MODEL and not hasattr(self, "ek1_formu")

    def guncel_inceleme_id(self) -> int | None:
        # Yeniden gönderim, aynı imzalı belge kullanılsa bile yeni bir tur başlatır.
        son_gecis = (
            self.history.filter(
                models.Q(durum=self.Durum.INCELEMEDE, history_type="+")
                | models.Q(
                    durum__in=(self.Durum.ON_KONTROLDE, self.Durum.INCELEMEDE),
                    history_change_reason__isnull=False,
                )
            )
            .values_list("pk", "durum")
            .first()
        )
        if son_gecis and son_gecis[1] == self.Durum.INCELEMEDE:
            return son_gecis[0]
        return None

    def hoca_kontrolu_ve_onceki_not(
        self, inceleme_id: int | None
    ) -> tuple[HocaKontrolu | None, str | None]:
        kontroller = self.hoca_kontrolleri.all()
        guncel = (
            kontroller.filter(inceleme_id=inceleme_id).select_related("yapan").first()
            if inceleme_id is not None
            else None
        )
        onceki_not = (
            kontroller.exclude(inceleme_id=inceleme_id)
            .exclude(duzeltme_notu="")
            .values_list("duzeltme_notu", flat=True)
            .first()
        )
        return guncel, onceki_not

    def clean_fields(self, exclude: set[str] | None = None) -> None:
        super().clean_fields(exclude=exclude)
        # EK-1 taslağındaki hatalı tarih, yalnız staj türünü düzenlemeyi engellemez.
        if exclude and {"baslangic_tarihi", "bitis_tarihi"}.intersection(exclude):
            return
        if (
            self.baslangic_tarihi
            and self.bitis_tarihi
            and self.bitis_tarihi < self.baslangic_tarihi
        ):
            raise ValidationError({"bitis_tarihi": "Bitiş tarihi başlangıçtan önce olamaz."})

    def refresh_from_db(
        self,
        using: str | None = None,
        fields: Iterable[str] | None = None,
        from_queryset: models.QuerySet[Basvuru] | None = None,
    ) -> None:
        if self._gecis is not None and fields is not None:
            # Bekleyen geçişi bırakırken hem durumu hem eşzamanlılık kaydını yenile.
            fields = {*fields, "durum"}
        super().refresh_from_db(using=using, fields=fields, from_queryset=from_queryset)
        self._gecis = None

    def _gecisi_hazirla(
        self, metod: Callable[[IslemYapan], None], yapan: IslemYapan, *, not_metni: str = ""
    ) -> None:
        # django-fsm, permission ayarını doğrudan yöntem çağrısında denetlemez.
        if not has_transition_perm(metod, yapan):
            raise PermissionDenied("Bu başvuru geçişi için yetkiniz yok.")
        if self._gecis is not None:
            raise ValueError("Yeni bir geçişten önce başvuruyu kaydedin.")
        if self._state.adding:
            raise ValueError("Geçişten önce başvuruyu kaydedin.")
        veritabani = router.db_for_write(type(self), instance=self)
        basvurular = type(self).objects.using(veritabani)
        if not basvurular.filter(pk=self.pk, ogrenci_id=self.ogrenci_id).exists():
            raise PermissionDenied("Başvurunun sahibi değişti veya başvuru artık mevcut değil.")
        self._gecis = yapan, self.durum, metod.__name__, self.ogrenci_id, not_metni

    def save(
        self,
        *,
        using: str | None = None,
        update_fields: Iterable[str] | None = None,
        **kwargs: object,
    ) -> None:
        if self._gecis is None:
            super().save(using=using, update_fields=update_fields, **kwargs)
            return

        from .bildirimler import bildirimleri_olustur

        yapan, eski_durum, metod_adi, ogrenci_id, not_metni = self._gecis
        if update_fields is not None:
            update_fields = {*update_fields, "durum", "guncelleme"}
        self._history_user = yapan if isinstance(yapan, Kullanici) else None
        self._change_reason = f"{eski_durum} → {self.durum}"
        if isinstance(yapan, OtomatikIslem):
            self._change_reason += f" ({yapan.value})"
        veritabani = using or router.db_for_write(type(self), instance=self)
        try:
            with transaction.atomic(using=veritabani):
                # Geçiş çağrısı ile kayıt arasında başvuru devredilmiş olabilir.
                guncel = type(self).objects.using(veritabani).select_for_update().get(pk=self.pk)
                if guncel.ogrenci_id != ogrenci_id or self.ogrenci_id != ogrenci_id:
                    raise PermissionDenied("Başvurunun sahibi değişti.")
                if guncel.durum != eski_durum:
                    raise ConcurrentTransition("Başvurunun durumu değişti.")
                if not has_transition_perm(getattr(guncel, metod_adi), yapan):
                    raise PermissionDenied("Bu başvuru geçişi için yetkiniz yok.")
                super().save(using=veritabani, update_fields=update_fields, **kwargs)
                bildirimleri_olustur(
                    self.pk, ogrenci_id, eski_durum, self.durum, not_metni, veritabani
                )
                if metod_adi in {"gonder", "yeniden_gonder"} and guncel.model_akisi:
                    belge_id = (
                        self.belgeler.using(veritabani)
                        .filter(etkin=True, tur=Belge.Tur.EK1_PDF)
                        .values_list("pk", flat=True)
                        .first()
                    )
                    if belge_id is not None:
                        transaction.on_commit(
                            partial(
                                DenetimIsi.objects.using(veritabani).create,
                                basvuru_id=self.pk,
                                belge_id=belge_id,
                            ),
                            using=veritabani,
                        )
        finally:
            del self._history_user, self._change_reason
        self._gecis = None

    @transition(
        field=durum, source=Durum.TASLAK, target=Durum.ON_KONTROLDE, permission=_kendi_basvurusu
    )
    def gonder(self, yapan: IslemYapan) -> None:
        self._gecisi_hazirla(self.gonder, yapan)

    @transition(
        field=durum,
        source=Durum.ON_KONTROLDE,
        target=Durum.DUZELTME_BEKLIYOR,
        permission=_on_kontrol,
    )
    def on_kontrol_duzeltme(self, yapan: IslemYapan) -> None:
        self._gecisi_hazirla(self.on_kontrol_duzeltme, yapan)

    @transition(
        field=durum, source=Durum.ON_KONTROLDE, target=Durum.INCELEMEDE, permission=_on_kontrol
    )
    def on_kontrol_temiz(self, yapan: IslemYapan) -> None:
        self._gecisi_hazirla(self.on_kontrol_temiz, yapan)

    @transition(
        field=durum,
        source=Durum.DUZELTME_BEKLIYOR,
        target=Durum.ON_KONTROLDE,
        permission=_kendi_basvurusu,
    )
    def yeniden_gonder(self, yapan: IslemYapan) -> None:
        self._gecisi_hazirla(self.yeniden_gonder, yapan)

    def komisyon_bakmadi(self) -> bool:
        """İncelemedeyken komisyon bu tur için henüz kontrol kaydetmedi (yalnız açmak sayılmaz).

        W-41 (H2): bir kez onaylanmış başvuru (ör. değişiklik kabulünden sonra) geri çekilemez;
        onay ve büro bildirimi sessizce taslağa düşmesin, iptal komisyondan geçer."""
        if self.history.filter(durum=self.Durum.ONAYLANDI).exists():
            return False
        if self.durum != self.Durum.INCELEMEDE:
            return True
        tur = self.guncel_inceleme_id()
        return tur is not None and not self.hoca_kontrolleri.filter(inceleme_id=tur).exists()

    @transition(
        field=durum,
        source=(Durum.ON_KONTROLDE, Durum.DUZELTME_BEKLIYOR, Durum.INCELEMEDE),
        target=Durum.TASLAK,
        permission=_kendi_basvurusu,
        conditions=[komisyon_bakmadi],
    )
    def geri_cek(self, yapan: IslemYapan) -> None:
        """Komisyon incelemeye almadan önce öğrenci başvurusunu taslağa döndürür."""
        self._gecisi_hazirla(self.geri_cek, yapan)

    @transition(
        field=durum, source=Durum.INCELEMEDE, target=Durum.REDDEDILDI, permission=_komisyon
    )
    def reddet(self, yapan: IslemYapan, *, not_metni: str = "") -> None:
        self._gecisi_hazirla(self.reddet, yapan, not_metni=not_metni)
        self.ret_gerekcesi = not_metni

    # K-39: öğrencinin yarıda bıraktığı başvuruyu komisyon gerekçeyle kapatır.
    KAPATILABILIR = (Durum.TASLAK, Durum.DUZELTME_BEKLIYOR, Durum.DEFTER_DUZELTME)

    @transition(field=durum, source=KAPATILABILIR, target=Durum.IPTAL, permission=_komisyon)
    def komisyon_kapat(self, yapan: IslemYapan, *, not_metni: str = "") -> None:
        self._gecisi_hazirla(self.komisyon_kapat, yapan, not_metni=not_metni)
        self.ret_gerekcesi = not_metni

    @transition(field=durum, source=TALEP_DURUMLARI, target=Durum.IPTAL, permission=_komisyon)
    def iptal_et(self, yapan: IslemYapan, *, not_metni: str = "") -> None:
        self._gecisi_hazirla(self.iptal_et, yapan, not_metni=not_metni)

    @transition(
        field=durum, source=TALEP_DURUMLARI, target=Durum.DUZELTME_BEKLIYOR, permission=_komisyon
    )
    def degisiklik_kabul(self, yapan: IslemYapan, *, not_metni: str = "") -> None:
        """Kabul edilen tarih/işyeri değişikliği: yeni form imzalatılıp yeniden onaylanır."""
        self._gecisi_hazirla(self.degisiklik_kabul, yapan, not_metni=not_metni)

    @transition(
        field=durum, source=Durum.DUZELTME_BEKLIYOR, target=Durum.INCELEMEDE, permission=_komisyon
    )
    def incelemeye_al(self, yapan: IslemYapan) -> None:
        self._gecisi_hazirla(self.incelemeye_al, yapan)

    @transition(
        field=durum, source=Durum.INCELEMEDE, target=Durum.DUZELTME_BEKLIYOR, permission=_komisyon
    )
    def duzeltme_iste(self, yapan: IslemYapan, *, not_metni: str = "") -> None:
        self._gecisi_hazirla(self.duzeltme_iste, yapan, not_metni=not_metni)

    @transition(field=durum, source=Durum.INCELEMEDE, target=Durum.ONAYLANDI, permission=_komisyon)
    def onayla(self, yapan: IslemYapan) -> None:
        self._gecisi_hazirla(self.onayla, yapan)

    @transition(
        field=durum, source=Durum.ONAYLANDI, target=Durum.BUROYA_GONDERILDI, permission=_komisyon
    )
    def buroya_gonder(self, yapan: IslemYapan) -> None:
        self._gecisi_hazirla(self.buroya_gonder, yapan)

    @transition(
        field=durum,
        source=Durum.BUROYA_GONDERILDI,
        target=Durum.KABUL_BELGESI_YUKLENDI,
        permission=_kendi_basvurusu,
    )
    def kabul_belgesi_yuklendi(self, yapan: IslemYapan) -> None:
        self._gecisi_hazirla(self.kabul_belgesi_yuklendi, yapan)

    @transition(
        field=durum, source=Durum.KABUL_BELGESI_YUKLENDI, target=Durum.STAJDA, permission=_is_akisi
    )
    def staji_baslat(self, yapan: IslemYapan) -> None:
        self._gecisi_hazirla(self.staji_baslat, yapan)

    @transition(
        field=durum, source=Durum.STAJDA, target=Durum.DEFTER_YUKLENDI, permission=_kendi_basvurusu
    )
    def defter_yukle(self, yapan: IslemYapan) -> None:
        self._gecisi_hazirla(self.defter_yukle, yapan)

    @transition(
        field=durum,
        source=Durum.DEFTER_YUKLENDI,
        target=Durum.DEFTER_DUZELTME,
        permission=_komisyon,
    )
    def defter_duzeltme_iste(self, yapan: IslemYapan, *, not_metni: str = "") -> None:
        self._gecisi_hazirla(self.defter_duzeltme_iste, yapan, not_metni=not_metni)

    @transition(
        field=durum,
        source=Durum.DEFTER_DUZELTME,
        target=Durum.DEFTER_YUKLENDI,
        permission=_kendi_basvurusu,
    )
    def defteri_yeniden_yukle(self, yapan: IslemYapan) -> None:
        self._gecisi_hazirla(self.defteri_yeniden_yukle, yapan)

    @transition(
        field=durum, source=Durum.DEFTER_YUKLENDI, target=Durum.SICIL_YUKLENDI, permission=_komisyon
    )
    def defteri_onayla(self, yapan: IslemYapan) -> None:
        self._gecisi_hazirla(self.defteri_onayla, yapan)

    def sicil_fisi_isaretli(self) -> bool:
        return (
            self.sicil_fisi_geldi_tarihi is not None
            and self.sicil_fisini_isaretleyen_id is not None
        )

    def sicil_fisini_isaretle(self, yapan: Kullanici) -> None:
        """Başvuru satırı kilitliyken kâğıt fişin teslimini kaydet."""
        if not _komisyon(self, yapan):
            raise PermissionDenied
        if self.durum != self.Durum.SICIL_YUKLENDI:
            raise TransitionNotAllowed("Sicil fişi bu durumda işaretlenemez.")
        if self.sicil_fisi_isaretli():
            return
        self.sicil_fisi_geldi_tarihi = timezone.now()
        self.sicil_fisini_isaretleyen = yapan
        self._history_user = yapan
        self._change_reason = "Sicil fişi kâğıt olarak geldi."
        try:
            self.save(update_fields=[
                "sicil_fisi_geldi_tarihi", "sicil_fisini_isaretleyen", "guncelleme",
            ])
        finally:
            del self._history_user, self._change_reason

    @transition(
        field=durum, source=Durum.SICIL_YUKLENDI, target=Durum.TAMAMLANDI, permission=_komisyon,
        conditions=[sicil_fisi_isaretli],
    )
    def tamamla(self, yapan: IslemYapan) -> None:
        self._gecisi_hazirla(self.tamamla, yapan)

    @transition(field=durum, source=Durum.TAMAMLANDI, target=Durum.AKTARILDI, permission=_komisyon)
    def aktar(self, yapan: IslemYapan) -> None:
        self._gecisi_hazirla(self.aktar, yapan)


def paket_yolu(paket: GonderimPaketi, dosya_adi: str) -> str:
    return f"{paket.tur.lower()}-paketleri/{dosya_adi}"


class GonderimPaketi(models.Model):
    class Tur(models.TextChoices):
        BURO = "BURO", "Staj bürosu"
        AKTARIM = "AKTARIM", "Staj aktarımı"

    class Durum(models.TextChoices):
        HAZIR = "HAZIR", "Excel hazır"
        KUYRUGA_ALINDI = "KUYRUGA_ALINDI", "E-posta kuyruğuna alındı"
        ELLE_GONDERILDI = "ELLE_GONDERILDI", "Elle gönderildi"

    olusturan = models.ForeignKey(Kullanici, on_delete=models.PROTECT, related_name="+")
    olusturma = models.DateTimeField(auto_now_add=True)
    tur = models.CharField(max_length=7, choices=Tur.choices, default=Tur.BURO)
    basvurular = models.ManyToManyField(Basvuru, related_name="gonderim_paketleri")
    dosya = models.FileField(upload_to=paket_yolu)
    alici_eposta = models.EmailField(blank=True)
    durum = models.CharField(max_length=16, choices=Durum.choices, default=Durum.HAZIR)

    class Meta:
        ordering = ("-olusturma", "-pk")

    def __str__(self) -> str:
        return f"{self.get_tur_display()} paketi {self.pk}"

    @property
    def dosya_adi(self) -> str:
        return f"staj-{self.tur.lower()}-paketi-{self.pk}.xlsx"


class StajBaslatmaKontrolu(models.Model):
    son_calisma = models.DateTimeField(null=True)


_KAYNAK_ISARETI = re.compile(r" ?\[\d+\]")
AD_MASKESI = "[ad gizlendi]"


def ad_maskele(metin: str, kisi: Kullanici | None) -> str:
    """Ö5: kişinin hesaptaki ad ve soyad sözcüklerini (büyük/küçük harf fark etmez) gizler."""
    if kisi is None:
        return metin
    for sozcuk in {*kisi.first_name.split(), *kisi.last_name.split()}:
        if len(sozcuk) > 2:
            metin = re.sub(rf"(?<!\w){re.escape(sozcuk)}(?!\w)", AD_MASKESI, metin, flags=re.I)
    return metin


class BotSorusu(models.Model):
    """K-37: soru botunun yanıtı; komisyon sonradan onaylar, düzenler ya da siler."""

    class Durum(models.TextChoices):
        BEKLIYOR = "BEKLIYOR", "Bekliyor"
        ONAYLANDI = "ONAYLANDI", "Onaylandı"
        DUZENLENDI = "DUZENLENDI", "Düzenlendi"
        SILINDI = "SILINDI", "Silindi"

    SSS_DURUMLARI = (Durum.ONAYLANDI, Durum.DUZENLENDI)
    KALDIRILDI = "Komisyon bu yanıtı kaldırdı, komisyona sorun."
    BILGI_YOK = "Bu konuda belgelerde bilgi bulamadım; staj komisyonuna sorun."
    MODEL_YOK = "Yapay zekâ şu an kullanılamıyor, ilgili bölümler:"
    # Model yanıtı değil: onaylanamaz, SSS'ye ancak komisyon yanıt yazınca girer.
    YER_TUTUCULAR = (BILGI_YOK, MODEL_YOK)
    YANIT_SINIRI = 4000

    # Boşsa komisyonun yayımladığı sık sorulan soru (K-38, göç 0019): öğrenci sorusu değil.
    soran = models.ForeignKey(
        Kullanici, on_delete=models.PROTECT, related_name="bot_sorulari", null=True, blank=True
    )
    soru = models.TextField("soru (maskeli)")
    yanit = models.TextField("yapay zekâ yanıtı")
    kaynaklar = models.JSONField("kaynaklar", default=list, blank=True)
    # Sık sorulanlardan gelen yanıt komisyonundur: model çağrılmaz, denetim beklemez.
    yapay_zeka = models.BooleanField("yapay zekâ yanıtı", default=True)
    kaynak_sss = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    ozet_kullanildi = models.BooleanField("başvuru özeti kullanıldı", default=False)
    komisyon_yaniti = models.TextField("komisyon yanıtı", blank=True)
    durum = models.CharField(max_length=10, choices=Durum.choices, default=Durum.BEKLIYOR)
    puan = models.PositiveSmallIntegerField(
        "puan", null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    sss = models.BooleanField("sık sorulanlarda", default=False)
    sss_soru = models.TextField("SSS'de soru", blank=True)
    sss_yanit = models.TextField("SSS'de yanıt", blank=True)
    inceleyen = models.ForeignKey(
        Kullanici, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    olusturma = models.DateTimeField(auto_now_add=True)
    guncelleme = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-pk",)
        verbose_name = "bot sorusu"
        verbose_name_plural = "bot soruları"

    def __str__(self) -> str:
        return f"Soru {self.pk}"

    @property
    def yer_tutucu(self) -> bool:
        return self.yapay_zeka and self.yanit in self.YER_TUTUCULAR

    @classmethod
    def yayimlanan(cls) -> models.QuerySet[BotSorusu]:
        """Ö5: SSS'de görünenler; öğrenci sorusu ancak komisyon SSS sorusunu yazdıysa."""
        return cls.objects.filter(sss=True, durum__in=cls.SSS_DURUMLARI).exclude(
            soran__isnull=False, sss_soru=""
        )

    @property
    def sss_te(self) -> bool:
        return self.sss and self.durum in self.SSS_DURUMLARI and bool(self.sss_gorunen_soru)

    @property
    def son_yanit(self) -> str:
        return self.komisyon_yaniti or self.yanit

    @property
    def sss_gorunen_soru(self) -> str:
        # Öğrencinin ham sorusu (ad, aile, sağlık bilgisi taşıyabilir) yayımlanmaz.
        return self.sss_soru or ("" if self.soran_id else self.soru)

    @property
    def sss_gorunen_yanit(self) -> str:
        """Yayımlanan yanıt: sorunun sahibinin adı gizlenir, [1] gibi kaynak işaretleri düşer."""
        metin = _KAYNAK_ISARETI.sub("", self.sss_yanit or self.son_yanit)
        return ad_maskele(metin, self.soran) if self.soran_id else metin

    @property
    def gorunen_yanit(self) -> str:
        if self.durum == self.Durum.SILINDI:
            return self.KALDIRILDI
        if self.kaynak_sss_id:
            # Kopya değil: kaynak düzeltilirse güncel metin, SSS'den çıkarsa kaldırıldı.
            kaynak = self.kaynak_sss
            return kaynak.sss_gorunen_yanit if kaynak.sss_te else self.KALDIRILDI
        return self.son_yanit

    @property
    def etiket(self) -> str:
        if self.gorunen_yanit == self.KALDIRILDI:
            return "Kaldırıldı"
        if self.komisyon_yaniti or not self.yapay_zeka:
            return "Komisyon yanıtı"
        if self.durum == self.Durum.ONAYLANDI:
            return "Yapay zekâ yanıtı · komisyon onayladı"
        return "Yapay zekâ yanıtı · komisyon kontrol edecek"


class Bildirim(models.Model):
    class Durum(models.TextChoices):
        BEKLIYOR = "BEKLIYOR", "Bekliyor"
        GONDERILDI = "GONDERILDI", "Gönderildi"
        HATA = "HATA", "Hata"
        IPTAL = "IPTAL", "İptal"

    basvuru = models.ForeignKey(
        Basvuru, on_delete=models.PROTECT, related_name="bildirimler", verbose_name="başvuru",
        null=True, blank=True,
    )
    paket = models.OneToOneField(
        GonderimPaketi, on_delete=models.PROTECT, related_name="bildirim", null=True, blank=True
    )
    soru = models.ForeignKey(
        BotSorusu, on_delete=models.PROTECT, related_name="+", null=True, blank=True
    )
    ek_dosya = models.FileField(blank=True)
    kaynak_durum = models.CharField(
        "kaynak durum", max_length=24, choices=Basvuru.Durum.choices, blank=True
    )
    hedef_durum = models.CharField(
        "hedef durum", max_length=24, choices=Basvuru.Durum.choices, blank=True
    )
    alici_eposta = models.EmailField("alıcı e-posta")
    komisyon_bildirimi = models.BooleanField("komisyon bildirimi", default=False)
    # W-41 (Ö6): üyelik ve şifre e-postaları da kuyruktan gider; metin bağlantı taşır,
    # gönderilince silinir ve yönetim ekranında gösterilmez.
    hesap_epostasi = models.BooleanField("hesap e-postası", default=False, editable=False)
    konu = models.CharField("konu", max_length=200)
    metin = models.TextField("metin")
    durum = models.CharField(
        "durum", max_length=10, choices=Durum.choices, default=Durum.BEKLIYOR
    )
    deneme_sayisi = models.PositiveSmallIntegerField("deneme sayısı", default=0)
    hata_metni = models.TextField("hata metni", blank=True)
    alinma_zamani = models.DateTimeField("alınma zamanı", null=True, blank=True)
    gonderilme_zamani = models.DateTimeField("gönderilme zamanı", null=True, blank=True)
    olusturma = models.DateTimeField("oluşturma", auto_now_add=True)
    guncelleme = models.DateTimeField("güncelleme", auto_now=True)

    class Meta:
        verbose_name = "bildirim"
        verbose_name_plural = "bildirimler"
        indexes = [models.Index(fields=["durum", "id"], name="bildirim_durum_id")]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        basvuru__isnull=False, paket__isnull=True, soru__isnull=True, ek_dosya=""
                    )
                    # W-36: bot yanıtı düzenlenince ya da silinince öğrenciye giden bildirim.
                    | models.Q(
                        basvuru__isnull=True, paket__isnull=True, soru__isnull=False, ek_dosya=""
                    )
                    | models.Q(
                        basvuru__isnull=True, paket__isnull=True, soru__isnull=True, ek_dosya="",
                        hesap_epostasi=True, komisyon_bildirimi=False,
                    )
                    | (
                        models.Q(
                            basvuru__isnull=True,
                            soru__isnull=True,
                            paket__isnull=False,
                            komisyon_bildirimi=False,
                            kaynak_durum=Basvuru.Durum.ONAYLANDI,
                            hedef_durum=Basvuru.Durum.BUROYA_GONDERILDI,
                        )
                        & ~models.Q(ek_dosya="")
                    )
                ),
                name="bildirim_basvuru_veya_ekli_paket",
            )
        ]

    def __str__(self) -> str:
        return f"Bildirim {self.pk}"


class SifreliKimlikAlani(models.TextField):
    def from_db_value(
        self, value: str | None, expression: object, connection: object
    ) -> str | None:
        if value is None:
            return None
        return Fernet(settings.TC_KIMLIK_KEY).decrypt(value.encode()).decode()

    def get_prep_value(self, value: str | None) -> str | None:
        if value is None:
            return None
        return Fernet(settings.TC_KIMLIK_KEY).encrypt(value.encode()).decode()


class Ek1Formu(models.Model):
    basvuru = models.OneToOneField(Basvuru, on_delete=models.PROTECT, related_name="ek1_formu")
    ogrenci_no = models.CharField("öğrenci numarası", max_length=32, blank=True)
    ad_soyad = models.CharField("ad soyad", max_length=128, blank=True)
    tc_kimlik = SifreliKimlikAlani("T.C. kimlik numarası", max_length=32, blank=True)
    uyruk = models.CharField("uyruk", max_length=64, blank=True)
    eposta = models.CharField("e-posta", max_length=254, blank=True)
    telefon = models.CharField("cep telefonu", max_length=32, blank=True)
    firma_adi = models.CharField("firma adı", max_length=255, blank=True)
    faaliyet_alani = models.CharField("faaliyet alanı", max_length=255, blank=True)
    firma_telefonu = models.CharField("firma telefonu", max_length=128, blank=True)
    firma_epostasi = models.CharField("firma e-postası", max_length=254, blank=True)
    calisan_sayisi = models.PositiveIntegerField(
        "çalışan sayısı", validators=[MinValueValidator(1)]
    )
    muhendis_sayisi = models.PositiveIntegerField(
        "mühendis sayısı", validators=[MinValueValidator(1)]
    )
    muhendis_alanlari = models.JSONField("mühendislik alanları", default=list)
    yurt_disi = models.CharField("yurt dışı stajı", max_length=5, blank=True)
    baslangic = models.DateField("staj başlangıç tarihi", null=True, blank=True)
    bitis = models.DateField("staj bitiş tarihi", null=True, blank=True)
    # K-38: pazartesi dışı başlangıçta zorunlu; kâğıda basılmaz.
    baslangic_gerekcesi = models.CharField(
        "pazartesi dışı başlangıç gerekçesi", max_length=300, blank=True
    )
    cumartesi = models.CharField("cumartesi çalışma", max_length=5, blank=True)
    ucret = models.CharField("ücret alıyor musunuz?", max_length=5, blank=True)
    kamu_kurumu = models.CharField("staj yeri kamu kurumu mu?", max_length=5, blank=True)
    devlet_katkisi = models.CharField(
        "işyeri ücretin bir kısmını devletten isteyecek mi?", max_length=5, blank=True
    )
    # Yalnız dönem stajı (EK-1A, Madde 6-c): haftanın staj günleri, 0=Pazartesi … 5=Cumartesi.
    staj_gunleri = models.JSONField("staj günleri", default=list, blank=True)
    ders_yok_beyani = models.BooleanField(
        "İşaretlediğim günlerde dersim veya sınavım yok", default=False
    )
    yetkili_ad_soyad = models.CharField("yetkilinin adı soyadı", max_length=128, blank=True)
    yetkili_unvan = models.CharField("yetkilinin unvanı", max_length=128, blank=True)
    yetkili_eposta = models.CharField("yetkilinin e-postası", max_length=254, blank=True)
    yetkili_telefon = models.CharField("yetkilinin telefonu", max_length=128, blank=True)

    class Meta:
        verbose_name = "EK-1 formu"
        verbose_name_plural = "EK-1 formları"

    def __str__(self) -> str:
        return f"EK-1 · Başvuru {self.basvuru_id}"

    @property
    def maskeli_kimlik(self) -> str:
        numara = self.tc_kimlik.partition("/")[0].strip()
        if len(numara) != 11 or not numara.isdecimal():
            return "******"
        return f"{numara[:3]}******{numara[-2:]}"


class Ek2Formu(models.Model):
    """EK-2'nin yalnız firmaya ve ödemeye ait alanları; öğrenci ve tarihler EK-1'den gelir."""

    basvuru = models.OneToOneField(Basvuru, on_delete=models.PROTECT, related_name="ek2_formu")
    # 11 haneli girişte firma sahibinin T.C. kimlik numarasıdır: şifreli saklanır.
    vergi_no = SifreliKimlikAlani("vergi numarası", max_length=11)
    dogum_tarihi = models.DateField("öğrencinin doğum tarihi")
    vergi_dairesi = models.CharField("vergi dairesi", max_length=128)
    sgk_sicil_no = models.CharField("SGK işyeri sicil numarası", max_length=26)
    firma_adresi = models.CharField("firma adresi", max_length=255)
    banka = models.CharField("banka", max_length=128)
    sube = models.CharField("şube", max_length=128)
    iban = models.CharField("IBAN", max_length=26)
    aylik_ucret = models.DecimalField(
        "aylık ücret (TL)", max_digits=10, decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )

    class Meta:
        verbose_name = "EK-2 formu"
        verbose_name_plural = "EK-2 formları"

    def __str__(self) -> str:
        return f"EK-2 · Başvuru {self.basvuru_id}"


def belge_yolu(belge: Belge, dosya_adi: str) -> str:
    return f"basvurular/{belge.basvuru_id}/{uuid4()}{Path(dosya_adi).suffix.lower()}"


class Belge(models.Model):
    class Tur(models.TextChoices):
        EK1_URETILEN = "EK1_URETILEN", "Oluşturulan EK-1"
        EK1_IMZALI = "EK1_IMZALI", "İmzalı EK-1 PDF"
        EK1_PDF = "EK1_PDF", "EK-1 PDF"
        EK1_EXCEL = "EK1_EXCEL", "EK-1 Excel"
        EK2_PDF = "EK2_PDF", "EK-2 PDF"
        EK2_URETILEN = "EK2_URETILEN", "Oluşturulan EK-2"
        KABUL_BELGESI = "KABUL_BELGESI", "Kabul belgesi"
        DEFTER = "DEFTER", "Staj defteri"
        # K-31: yalnız hoca elle bakar; hiçbir modele gönderilmez.
        DERS_PROGRAMI = "DERS_PROGRAMI", "Ders programı"
        TALEP_BELGESI = "TALEP_BELGESI", "Talep belgesi"
        SAGLIK_RAPORU = "SAGLIK_RAPORU", "Sağlık raporu"

    basvuru = models.ForeignKey(
        Basvuru, on_delete=models.PROTECT, related_name="belgeler", verbose_name="başvuru"
    )
    tur = models.CharField("tür", max_length=13, choices=Tur.choices)
    dosya = models.FileField(upload_to=belge_yolu)
    ozgun_ad = models.CharField("özgün dosya adı", max_length=255)
    boyut = models.PositiveIntegerField("boyut (bayt)")
    sha256 = models.CharField("SHA-256 özeti", max_length=64)
    yukleme_zamani = models.DateTimeField("yükleme zamanı", auto_now_add=True)
    yukleyen = models.ForeignKey(
        Kullanici, on_delete=models.PROTECT, related_name="+", verbose_name="yükleyen"
    )
    etkin = models.BooleanField(default=True)

    class Meta:
        verbose_name = "belge"
        verbose_name_plural = "belgeler"
        ordering = ("-yukleme_zamani", "-pk")
        constraints = [
            models.UniqueConstraint(
                fields=("basvuru", "tur"),
                condition=models.Q(etkin=True),
                name="basvuru_tur_tek_etkin_belge",
            )
        ]

    def __str__(self) -> str:
        return f"{self.get_tur_display()} ({self.ozgun_ad})"


class Talep(models.Model):
    """Onaydan sonra değişiklik/iptal talebi ya da stajdaki sağlık raporu; kararı komisyon verir."""

    class Tur(models.TextChoices):
        TARIH = "TARIH", "Tarih değişikliği"
        ISYERI = "ISYERI", "İşyeri değişikliği"
        IPTAL = "IPTAL", "İptal"
        RAPOR = "RAPOR", "Sağlık raporu"

    class Durum(models.TextChoices):
        BEKLIYOR = "BEKLIYOR", "Komisyonda"
        KABUL = "KABUL", "Kabul edildi"
        RET = "RET", "Reddedildi"

    basvuru = models.ForeignKey(Basvuru, on_delete=models.PROTECT, related_name="talepler")
    tur = models.CharField("tür", max_length=6, choices=Tur.choices)
    gerekce = models.TextField("gerekçe", max_length=1000, blank=True)
    rapor_baslangic = models.DateField("rapor başlangıcı", null=True, blank=True)
    rapor_bitis = models.DateField("rapor bitişi", null=True, blank=True)
    belge = models.ForeignKey(
        Belge, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    durum = models.CharField(max_length=8, choices=Durum.choices, default=Durum.BEKLIYOR)
    karar_notu = models.TextField("karar notu", max_length=1000, blank=True)
    karar_veren = models.ForeignKey(
        Kullanici, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    karar_zamani = models.DateTimeField(null=True, blank=True)
    olusturma = models.DateTimeField(auto_now_add=True)
    history = HistoricalRecords()

    class Meta:
        verbose_name = "talep"
        verbose_name_plural = "talepler"
        ordering = ("-olusturma", "-pk")
        constraints = [
            # Aynı anda tek açık değişiklik/iptal talebi ve tek açık rapor.
            models.UniqueConstraint(
                fields=("basvuru",),
                condition=models.Q(durum="BEKLIYOR") & ~models.Q(tur="RAPOR"),
                name="basvuru_tek_acik_talep",
            ),
            models.UniqueConstraint(
                fields=("basvuru",),
                condition=models.Q(durum="BEKLIYOR", tur="RAPOR"),
                name="basvuru_tek_acik_rapor",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_tur_display()} · Başvuru {self.basvuru_id}"

    @property
    def gun_sayisi(self) -> int | None:
        """Raporun staj günlerine denk gelen iş günü (karar öncesi bilgi için)."""
        if self.tur != self.Tur.RAPOR:
            return None
        return len(self.basvuru.rapor_gunleri(self.rapor_baslangic, self.rapor_bitis))


class DefterSayfaNotu(models.Model):
    basvuru = models.ForeignKey(Basvuru, on_delete=models.PROTECT, related_name="defter_notlari")
    belge = models.ForeignKey(Belge, on_delete=models.PROTECT, related_name="sayfa_notlari")
    sayfa_no = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    not_metni = models.TextField(blank=True)
    yazan = models.ForeignKey(Kullanici, on_delete=models.PROTECT, related_name="+")
    olusturma = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("sayfa_no",)
        constraints = [
            models.UniqueConstraint(fields=("belge", "sayfa_no"), name="defter_sayfa_tek_not")
        ]


class BelgeErisimKaydi(models.Model):
    belge = models.ForeignKey(
        Belge, on_delete=models.PROTECT, verbose_name="belge", null=True, blank=True
    )
    paket = models.ForeignKey(
        GonderimPaketi, on_delete=models.PROTECT, related_name="erisim_kayitlari",
        null=True, blank=True,
    )
    kullanici = models.ForeignKey(
        Kullanici, on_delete=models.PROTECT, related_name="+", verbose_name="kullanıcı"
    )
    erisim_zamani = models.DateTimeField("erişim zamanı", auto_now_add=True)

    class Meta:
        verbose_name = "belge erişim kaydı"
        verbose_name_plural = "belge erişim kayıtları"
        ordering = ("-erisim_zamani", "-pk")
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(belge__isnull=False, paket__isnull=True)
                    | models.Q(belge__isnull=True, paket__isnull=False)
                ),
                name="erisim_belge_veya_paket",
            )
        ]

    def __str__(self) -> str:
        kaynak = f"Paket {self.paket_id}" if self.paket_id else f"Belge {self.belge_id}"
        return f"{kaynak} · erişim {self.pk}"


class DenetimIsi(models.Model):
    class Tur(models.TextChoices):
        MODEL = "MODEL", "Model ön kontrolü"
        EK1_URETIM = "EK1_URETIM", "EK-1 üretimi"
        EK2_URETIM = "EK2_URETIM", "EK-2 üretimi"

    class Durum(models.TextChoices):
        BEKLIYOR = "BEKLIYOR", "Bekliyor"
        CALISIYOR = "CALISIYOR", "Çalışıyor"
        BITTI = "BITTI", "Bitti"
        HATA = "HATA", "Hata"
        IPTAL = "IPTAL", "İptal"

    basvuru = models.ForeignKey(Basvuru, on_delete=models.PROTECT)
    tur = models.CharField(max_length=10, choices=Tur.choices, default=Tur.MODEL)
    belge = models.ForeignKey(
        Belge, on_delete=models.PROTECT, related_name="denetim_isleri", null=True
    )
    durum = models.CharField(max_length=9, choices=Durum.choices, default=Durum.BEKLIYOR)
    deneme_sayisi = models.PositiveSmallIntegerField(default=0)
    hata_metni = models.TextField(blank=True)
    alinma_zamani = models.DateTimeField(null=True, blank=True)
    olusturma = models.DateTimeField(auto_now_add=True)
    guncelleme = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "denetim işi"
        verbose_name_plural = "denetim işleri"
        indexes = [models.Index(fields=["durum", "id"], name="denetim_isi_durum_id")]

    def __str__(self) -> str:
        return f"Denetim işi {self.pk}"


class DenetimSonucu(models.Model):
    denetim_isi = models.OneToOneField(
        DenetimIsi, on_delete=models.PROTECT, related_name="sonuc", null=True
    )
    belge = models.ForeignKey(Belge, on_delete=models.PROTECT)
    olusturma = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "denetim sonucu"
        verbose_name_plural = "denetim sonuçları"

    def __str__(self) -> str:
        return f"Denetim sonucu {self.pk}"


class MaddeSonucu(models.Model):
    class KararTuru(models.TextChoices):
        KURAL = MotorKararTuru.KURAL.value, MotorKararTuru.KURAL.value
        MODEL = MotorKararTuru.MODEL.value, MotorKararTuru.MODEL.value
        MODEL_PDF = MotorKararTuru.MODEL_PDF.value, MotorKararTuru.MODEL_PDF.value
        HOCA = "HOCA", "Hoca"

    class Etiket(Enum):
        KARSILIYOR = "Kuralı karşılıyor"
        DURDUR = "Gönderimi durdur"
        UYARI = "Uyarı"
        YENIDEN_TARA = "Yeniden tara"
        KAPSAM_DISI = "Kapsam dışı"

    sonuc = models.ForeignKey(DenetimSonucu, on_delete=models.PROTECT, related_name="maddeler")
    madde = models.PositiveSmallIntegerField()
    baslik = models.CharField(max_length=255)
    karar = models.CharField(max_length=11, choices=[(k.value, k.value) for k in Karar])
    karar_turu = models.CharField(max_length=9, choices=KararTuru.choices)
    gerekce = models.TextField()
    kanit = models.JSONField(default=dict, blank=True)
    history = HistoricalRecords()

    class Meta:
        verbose_name = "madde sonucu"
        verbose_name_plural = "madde sonuçları"
        ordering = ("madde",)
        constraints = [models.UniqueConstraint(fields=("sonuc", "madde"), name="sonuc_tek_madde")]

    def __str__(self) -> str:
        return f"Madde {self.madde} · sonuç {self.sonuc_id}"

    @property
    def etiket(self) -> Etiket:
        if self.karar == Karar.YANLIS:
            return (
                self.Etiket.DURDUR if self.karar_turu == self.KararTuru.KURAL else self.Etiket.UYARI
            )
        return {
            Karar.DOGRU: self.Etiket.KARSILIYOR,
            Karar.BELIRSIZ: self.Etiket.YENIDEN_TARA,
            Karar.KAPSAM_DISI: self.Etiket.KAPSAM_DISI,
        }[self.karar]

    @property
    def itiraz_edilebilir(self) -> bool:
        return self.madde in {19, 20, 22} and self.karar_turu in {
            self.KararTuru.MODEL, self.KararTuru.MODEL_PDF
        } and self.etiket is self.Etiket.UYARI


class HocaKontrolu(models.Model):
    """Her kayıt, bir inceleme turundaki kontrol listesinin bir sürümüdür."""

    class Secim(models.TextChoices):
        UYGUN = "UYGUN", "Uygun"
        UYGUN_DEGIL = "UYGUN_DEGIL", "Uygun değil"

    MADDELER = {
        "firma_kasesi": 19,
        "yetkili_imzasi": 20,
        "onay_tarihi": 21,
        "ogrenci_imzasi": 22,
        "ayni_nusha": None,
    }
    DONEM_MADDELERI = {"ders_gunleri": None}
    # W-33: yalnız EK-2 gereken başvuruda; hoca imzalı EK-2'ye gözle bakar (K-22).
    EK2_MADDELERI = {"ek2_kase": None, "ek2_imza": None}
    # Ekranda görünen kısa ad; uzun kural metni alanın etiketinde.
    KISA_ADLAR = {
        "firma_kasesi": "Kaşe", "yetkili_imzasi": "Yetkili imzası", "onay_tarihi": "Onay tarihi",
        "ogrenci_imzasi": "Öğrenci imzası", "ayni_nusha": "Form aynı",
        "ders_gunleri": "Ders günleri", "ek2_kase": "EK-2 kaşe", "ek2_imza": "EK-2 imza",
    }

    basvuru = models.ForeignKey(Basvuru, on_delete=models.PROTECT, related_name="hoca_kontrolleri")
    inceleme = models.ForeignKey("HistoricalBasvuru", on_delete=models.PROTECT)
    yapan = models.ForeignKey(Kullanici, on_delete=models.PROTECT)
    firma_kasesi = models.CharField(
        "19. Kaşe var (firma kaşesi ya da yetkilinin adını ve unvanını taşıyan "
        "ıslak isim kaşesi), ıslak, yapıştırılmamış",
        max_length=11, choices=Secim.choices, blank=True,
    )
    yetkili_imzasi = models.CharField(
        "20. Yetkili imzası var, ıslak ve yapıştırılmamış",
        max_length=11, choices=Secim.choices, blank=True,
    )
    onay_tarihi = models.CharField(
        "21. Onay tarihi doğru ve zamanında", max_length=11, choices=Secim.choices, blank=True
    )
    ogrenci_imzasi = models.CharField(
        "22. Öğrenci imzası var, ıslak ve yapıştırılmamış",
        max_length=11, choices=Secim.choices, blank=True,
    )
    ayni_nusha = models.CharField(
        "İmzalı nüsha sistemin ürettiği formla aynı (bilgiler değiştirilmemiş)",
        max_length=11, choices=Secim.choices, blank=True,
    )
    # K-31: sistem ders programını bilmez; yalnız dönem stajında hoca elle bakar.
    ders_gunleri = models.CharField(
        "İşaretli staj günleri öğrencinin ders/sınav günleriyle çakışmıyor",
        max_length=11, choices=Secim.choices, blank=True,
    )
    ek2_kase = models.CharField(
        "İmzalı EK-2'de firma kaşesi var", max_length=11, choices=Secim.choices, blank=True
    )
    ek2_imza = models.CharField(
        "İmzalı EK-2'de öğrenci ve firma imzaları var",
        max_length=11, choices=Secim.choices, blank=True,
    )
    not_metni = models.TextField("Kontrol notu (isteğe bağlı)", blank=True)
    duzeltme_notu = models.TextField(blank=True)
    olusturma = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-pk",)

    @property
    def maddeler(self) -> dict[str, int | None]:
        maddeler = self.MADDELER
        if self.basvuru.donem_staji:
            maddeler = maddeler | self.DONEM_MADDELERI
        if self.basvuru.ek2_gerekli:
            maddeler = maddeler | self.EK2_MADDELERI
        return maddeler

    @classmethod
    def onay_icin(cls, maddeler: Iterable[str]) -> list[str]:
        """Onay için uygun olması gerekenler: EK-2 satırları yalnız EK2_ENGELLER açıkken."""
        return [a for a in maddeler if EK2_ENGELLER or a not in cls.EK2_MADDELERI]

    @property
    def tumu_uygun(self) -> bool:
        return all(
            getattr(self, alan) == self.Secim.UYGUN for alan in self.onay_icin(self.maddeler)
        )

    @property
    def kararlar(self) -> list[tuple[str, str]]:
        return [
            (
                str(self._meta.get_field(alan).verbose_name),
                self.Secim(getattr(self, alan)).label if getattr(self, alan) else "Seçilmedi",
            )
            for alan in self.maddeler
        ]

    def reddedildi(self, alanlar: Iterable[str]) -> bool:
        return any(getattr(self, alan) == self.Secim.UYGUN_DEGIL for alan in alanlar)

    def reddedilen_nushalari_dusur(self) -> None:
        """Düzeltme isterken: reddedilen imzalı EK-2 ve (K-39 eki) imza/kaşesi reddedilen EK-1
        düşer, form değişmese de yeni nüsha şarttır; aynı dosya geri yüklenemez (views)."""
        turler = [
            tur
            for tur, alanlar in (
                (Belge.Tur.EK2_PDF, self.EK2_MADDELERI), (Belge.Tur.EK1_IMZALI, self.MADDELER)
            )
            if self.reddedildi(alanlar)
        ]
        if turler:
            self.basvuru.belgeler.filter(tur__in=turler, etkin=True).update(etkin=False)

    def duzeltme_metni(self, not_metni: str) -> str:
        uygun_olmayanlar = [
            str(self._meta.get_field(alan).verbose_name)
            for alan in self.maddeler
            if getattr(self, alan) == self.Secim.UYGUN_DEGIL
        ]
        if not uygun_olmayanlar:
            return not_metni
        return "\n".join((not_metni, "", "Uygun bulunmayan kontroller:", *(
            f"• {etiket}" for etiket in uygun_olmayanlar
        )))


class Itiraz(models.Model):
    madde_sonucu = models.OneToOneField(
        MaddeSonucu, on_delete=models.PROTECT, related_name="itiraz"
    )
    metin = models.CharField(max_length=500)
    olusturma = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "itiraz"
        verbose_name_plural = "itirazlar"

    def __str__(self) -> str:
        return f"İtiraz {self.pk}"


@receiver(pre_create_historical_record, sender=Basvuru.history.model)
def basvuru_gecmisine_eposta_kaydet(
    history_instance: BasvuruGecmisAlanlari, history_user: Kullanici | None, **kwargs: object
) -> None:
    if history_user is not None:
        history_instance.islem_yapan_eposta = history_user.email


def nulsuz(deger: object) -> object:
    """PostgreSQL metin ve JSON alanları NUL (0x00) taşıyamaz; dış metinden ayıklanır."""
    if isinstance(deger, str):
        return deger.replace("\x00", "")
    if isinstance(deger, dict):
        return {nulsuz(k): nulsuz(v) for k, v in deger.items()}
    if isinstance(deger, list):
        return [nulsuz(v) for v in deger]
    return deger


@receiver(models.signals.pre_save)
def metinlerden_nul_ayikla(
    sender: type[models.Model], instance: models.Model, **kwargs: object
) -> None:
    # Formlar NUL'u zaten reddeder; ORM, PDF ve model yanıtı yolları da veritabanına NUL'suz yazar.
    if sender._meta.app_label != "basvurular":
        return
    for alan in sender._meta.concrete_fields:
        if isinstance(alan, (models.CharField, models.TextField, models.JSONField)):
            deger = getattr(instance, alan.attname)
            if (temiz := nulsuz(deger)) != deger:
                setattr(instance, alan.attname, temiz)
