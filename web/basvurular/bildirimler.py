import re
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage, send_mail
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import F, Q, QuerySet
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from .belgeler import XLSX_ICERIK_TURU
from .models import Basvuru, Bildirim, Ek1Formu, GonderimPaketi, Kullanici, Talep

_KONULAR = {
    Basvuru.Durum.INCELEMEDE: "Başvurunuz komisyona ulaştı",
    Basvuru.Durum.DUZELTME_BEKLIYOR: "Başvurunuz düzeltme bekliyor",
    Basvuru.Durum.ONAYLANDI: "Başvurunuz onaylandı",
    Basvuru.Durum.BUROYA_GONDERILDI: "Başvurunuz staj bürosuna gönderildi",
    Basvuru.Durum.DEFTER_DUZELTME: "Staj defteriniz düzeltme bekliyor",
    Basvuru.Durum.TAMAMLANDI: "Başvurunuz tamamlandı",
    Basvuru.Durum.REDDEDILDI: "Başvurunuz reddedildi",
    Basvuru.Durum.IPTAL: "Başvurunuz iptal edildi",
}
# W-41 X1: öğrencinin sistem dışında yapacağı iş e-postada da yazar.
_SONRAKI = {
    Basvuru.Durum.ONAYLANDI: "Formun ıslak imzalı, kaşeli aslını bölüm sekreterliğine verin.",
    Basvuru.Durum.BUROYA_GONDERILDI: "İşyerinden aldığınız imzalı kabul belgesini yükleyin.",
}
_NOT_BASLIKLARI = {Basvuru.Durum.REDDEDILDI: "Gerekçe", Basvuru.Durum.IPTAL: "Komisyonun notu"}
_DENEME_SINIRI = 3
# Serbest metne yazılmış kimlik ve telefon numaralarını da e-postadan çıkar.
_AYIRAC = r"[ \t\u00a0\u202f().‐‑–—/_-]"
_NUMARA = re.compile(rf"\+?\(?\d(?:{_AYIRAC}*\d){{6,}}")
# Bot soruları tarih içerir: tarih ve yıl aralığı korunur, en az 10 haneli diziler
# (telefon, T.C.) gizlenir.
_TARIH = (
    r"(?<!\d)(?:\d{1,2}([./-])\d{1,2}\%s(?:19|20)\d\d"
    r"|(?:19|20)\d\d-\d\d-\d\d|(?:19|20)\d\d *[-–/] *(?:19|20)\d\d)(?!\d)"
)
_BOT_NUMARA = re.compile(
    rf"(?P<tarih>{_TARIH % 2})|\+?\(?\d(?:{_AYIRAC}*(?!{_TARIH % 3})\d){{9,}}"
)
NUMARA_MASKESI = "[numara gizlendi]"


def numaralari_maskele(metin: str) -> str:
    return _NUMARA.sub(NUMARA_MASKESI, metin)


def bot_numaralarini_maskele(metin: str) -> str:
    return _BOT_NUMARA.sub(lambda eslesme: eslesme["tarih"] or NUMARA_MASKESI, metin)


def buro_adresi_izinli(adres: str) -> bool:
    try:
        validate_email(adres)
    except ValidationError:
        return False
    return adres.rsplit("@", 1)[-1].lower() == settings.BURO_IZINLI_ALAN_ADI.lower()


@transaction.atomic
def hatali_bildirimleri_yeniden_kuyruga_al(bildirimler: QuerySet[Bildirim]) -> tuple[int, str]:
    # Hesap e-postasının bağlantısı HATA'da silinir; öğrenci yeni bağlantı ister.
    hatali_bildirimler = bildirimler.filter(durum=Bildirim.Durum.HATA, hesap_epostasi=False)
    kuyruk_alanlari = dict(
        durum=Bildirim.Durum.BEKLIYOR,
        deneme_sayisi=0,
        hata_metni="",
        alinma_zamani=None,
        guncelleme=timezone.now(),
    )
    sayi = hatali_bildirimler.filter(paket__isnull=True).update(**kuyruk_alanlari)
    paket_bildirimleri = hatali_bildirimler.filter(paket__isnull=False)
    adres = settings.BURO_EPOSTA
    if not buro_adresi_izinli(adres):
        hata = ""
        if paket_bildirimleri.exists():
            hata = (
                "Büro e-posta adresi izin verilen üniversite alan adında olmalıdır."
                if adres else "Büro e-posta adresi ayarlanmamış (BURO_EPOSTA)."
            )
        return sayi, hata

    paket_idleri = list(
        paket_bildirimleri.select_for_update(of=("self",)).order_by("pk")
        .values_list("paket_id", flat=True)
    )
    sayi += paket_bildirimleri.filter(paket_id__in=paket_idleri).update(
        alici_eposta=adres, **kuyruk_alanlari
    )
    GonderimPaketi.objects.filter(pk__in=paket_idleri).update(alici_eposta=adres)
    return sayi, ""


def bildirimleri_olustur(
    basvuru_id: int,
    ogrenci_id: int,
    kaynak_durum: str,
    hedef_durum: str,
    not_metni: str,
    veritabani: str,
) -> None:
    if hedef_durum not in _KONULAR:
        return

    kullanicilar = Kullanici.objects.using(veritabani)
    ogrenci = kullanicilar.only("first_name", "last_name", "email").get(pk=ogrenci_id)
    ad = ogrenci.get_full_name() or (
        Ek1Formu.objects.using(veritabani)
        .filter(basvuru_id=basvuru_id)
        .values_list("ad_soyad", flat=True)
        .first()
    )
    alicilar = [(ogrenci.email, False)]
    if hedef_durum == Basvuru.Durum.INCELEMEDE:
        komisyon = kullanicilar.filter(
            rol=Kullanici.Rol.KOMISYON, bildirim_al=True, is_active=True
        )
        alicilar.extend(
            (eposta, True)
            for eposta in komisyon.exclude(pk=ogrenci_id).values_list("email", flat=True)
        )

    baglam = {
        "ad": numaralari_maskele(ad or ""),
        "basvuru_id": basvuru_id,
        "durum": Basvuru.Durum(hedef_durum).label,
        "not_metni": numaralari_maskele(not_metni),
        "not_basligi": _NOT_BASLIKLARI.get(hedef_durum, "Düzeltme notu"),
        "sonraki": _SONRAKI.get(hedef_durum, ""),
    }
    bildirimler = []
    for eposta, komisyon_bildirimi in alicilar:
        if komisyon_bildirimi:
            konu, sayfa = "Yeni başvuru inceleme bekliyor", "komisyon_basvuru_ayrinti"
        else:
            konu, sayfa = _KONULAR[hedef_durum], "basvuru_ayrinti"
        baglanti = settings.SITE_URL.rstrip("/") + reverse(sayfa, args=[basvuru_id])
        bildirimler.append(
            Bildirim(
                basvuru_id=basvuru_id,
                kaynak_durum=kaynak_durum,
                hedef_durum=hedef_durum,
                alici_eposta=eposta,
                komisyon_bildirimi=komisyon_bildirimi,
                konu=konu,
                metin=render_to_string(
                    "basvurular/eposta/durum.txt", {**baglam, "baglanti": baglanti}
                ).strip(),
            )
        )
    Bildirim.objects.using(veritabani).bulk_create(bildirimler)


def talep_bildirimi(talep: Talep) -> None:
    """Açık talep komisyona; durumu değiştirmeyen karar (ret, rapor) öğrenciye gider.

    Komisyon e-postasında serbest metin yok: tür ve bağlantı yeter.
    """
    if talep.durum == Talep.Durum.BEKLIYOR:
        alicilar = Kullanici.objects.filter(
            rol=Kullanici.Rol.KOMISYON, bildirim_al=True, is_active=True
        )
        hedefler = [
            (eposta, True, "komisyon_talep")
            for eposta in alicilar.values_list("email", flat=True)
        ]
        konu = f"Yeni talep: {talep.get_tur_display()}"
    else:
        hedefler = [(talep.basvuru.ogrenci.email, False, "basvuru_ayrinti")]
        konu = f"{talep.get_tur_display()} talebiniz: {talep.get_durum_display().lower()}"
    site = settings.SITE_URL.rstrip("/")
    Bildirim.objects.bulk_create(
        Bildirim(
            basvuru_id=talep.basvuru_id,
            alici_eposta=eposta,
            komisyon_bildirimi=komisyona,
            konu=konu,
            metin=render_to_string("basvurular/eposta/talep.txt", {
                "basvuru_id": talep.basvuru_id,
                "konu": konu,
                "not_metni": "" if komisyona else numaralari_maskele(talep.karar_notu),
                "baglanti": site + reverse(
                    sayfa, args=[talep.pk if komisyona else talep.basvuru_id]
                ),
            }).strip(),
        )
        for eposta, komisyona, sayfa in hedefler
    )


def buro_degisiklik_bildirimi(
    basvuru: Basvuru, tur: str, *, iptal: bool, staj_yapildi: bool = False
) -> bool:
    """Ö4: büroya gitmiş başvurunun kabul edilen iptali/değişikliği büroya da e-postayla gider.

    Yalnız büronun zaten aldığı bilgiler (ad, numara, tarihler); adres izinli değilse yazılmaz.
    """
    adres = settings.BURO_EPOSTA
    if not buro_adresi_izinli(adres):
        return False
    ek1 = getattr(basvuru, "ek1_formu", None)
    ilk = (ek1 and ek1.baslangic) or basvuru.baslangic_tarihi
    son = (ek1 and ek1.bitis) or basvuru.bitis_tarihi
    if staj_yapildi:
        # Staj yapılmıştı (defter düzeltmede): SGK girişi geçmişte kalır, yalnız kayıt kapanır.
        sonuc_satiri = "Defter onaylanmadan başvuru komisyonca kapatıldı; staj kabul edilmedi."
    else:
        sonuc = (
            "iptal edildi; SGK girişi yapılmamalı."
            if iptal
            else "yeniden onaya döndü; güncel bilgiler onaydan sonra yeni listeyle gelecek."
        )
        sonuc_satiri = f"{tur} kabul edildi: başvuru {sonuc}"
    satirlar = [
        f"Öğrenci: {basvuru.ogrenci_adi}",
        f"Öğrenci no: {basvuru.ogrenci_numarasi}",
        f"Evrak no: {basvuru.evrak_no}",
        f"{'Staj' if staj_yapildi else 'Eski staj'} tarihleri: {ilk:%d.%m.%Y} – {son:%d.%m.%Y}"
        if ilk and son
        else "",
        sonuc_satiri,
    ]
    Bildirim.objects.create(
        basvuru=basvuru,
        alici_eposta=adres,
        konu=f"Staj {tur.lower()}: {basvuru.evrak_no}",
        metin="\n".join(filter(None, satirlar)),
    )
    return True


def _bekleyen_bildirimi_al() -> Bildirim | None:
    simdi = timezone.now()
    zaman_asimi = simdi - timedelta(seconds=settings.BILDIRIM_IS_ZAMAN_ASIMI_SANIYE)
    bekleyenler = Bildirim.objects.filter(durum=Bildirim.Durum.BEKLIYOR)
    asilan = bekleyenler.filter(alinma_zamani__lte=zaman_asimi, deneme_sayisi__gte=_DENEME_SINIRI)
    asilan.filter(hesap_epostasi=True).update(metin="")
    asilan.update(
        durum=Bildirim.Durum.HATA,
        hata_metni="Son gönderim denemesi zaman aşımına uğradı.",
        alinma_zamani=None,
        guncelleme=simdi,
    )
    alinabilir = bekleyenler.filter(
        Q(alinma_zamani=None) | Q(alinma_zamani__lte=zaman_asimi),
        deneme_sayisi__lt=_DENEME_SINIRI,
    )
    while (pk := alinabilir.order_by("pk").values_list("pk", flat=True).first()) is not None:
        with transaction.atomic():
            alinma = timezone.now()
            # Koşullu UPDATE ile aynı denemeyi yalnız bir işçi alabilir.
            if alinabilir.filter(pk=pk).update(
                alinma_zamani=alinma, deneme_sayisi=F("deneme_sayisi") + 1, guncelleme=alinma
            ):
                return Bildirim.objects.get(pk=pk)
    return None


def _epostayi_gonder(bildirim: Bildirim) -> int:
    alicilar = [bildirim.alici_eposta]
    if not bildirim.paket_id:
        return send_mail(
            bildirim.konu, bildirim.metin, settings.DEFAULT_FROM_EMAIL, alicilar, using="default"
        )

    if (
        bildirim.alici_eposta != settings.BURO_EPOSTA
        or not buro_adresi_izinli(bildirim.alici_eposta)
    ):
        raise ValueError("Paket alıcısı güncel ve izinli büro adresi olmalıdır.")
    eposta = EmailMessage(bildirim.konu, bildirim.metin, settings.DEFAULT_FROM_EMAIL, alicilar)
    with bildirim.ek_dosya.open("rb") as ek:
        eposta.attach(bildirim.paket.dosya_adi, ek.read(), XLSX_ICERIK_TURU)
    return eposta.send(using="default")


def bekleyen_bildirimi_gonder() -> bool:
    bildirim = _bekleyen_bildirimi_al()
    if bildirim is None:
        return False

    aktif_deneme = Bildirim.objects.filter(
        pk=bildirim.pk,
        durum=Bildirim.Durum.BEKLIYOR,
        alinma_zamani=bildirim.alinma_zamani,
        deneme_sayisi=bildirim.deneme_sayisi,
    )
    if bildirim.komisyon_bildirimi and not Kullanici.objects.filter(
        email=bildirim.alici_eposta, rol=Kullanici.Rol.KOMISYON, bildirim_al=True, is_active=True
    ).exists():
        aktif_deneme.update(
            durum=Bildirim.Durum.IPTAL,
            hata_metni="",
            alinma_zamani=None,
            guncelleme=timezone.now(),
        )
        return True

    try:
        gonderilen = _epostayi_gonder(bildirim)
        if gonderilen != 1:
            raise RuntimeError("E-posta arka ucu gönderimi doğrulamadı.")
    except Exception as hata:
        son_deneme = bildirim.deneme_sayisi >= _DENEME_SINIRI
        # Gönderilemeyen hesap e-postasının belirteçli bağlantısı da veritabanında kalmasın.
        ek = {"metin": ""} if son_deneme and bildirim.hesap_epostasi else {}
        aktif_deneme.update(
            **ek,
            durum=Bildirim.Durum.HATA if son_deneme else Bildirim.Durum.BEKLIYOR,
            hata_metni=f"{type(hata).__name__}: {hata}",
            alinma_zamani=None,
            guncelleme=timezone.now(),
        )
    else:
        simdi = timezone.now()
        # Hesap e-postasının bağlantısı (belirteç) gönderildikten sonra veritabanında kalmasın.
        ek = {"metin": ""} if bildirim.hesap_epostasi else {}
        aktif_deneme.update(
            **ek,
            durum=Bildirim.Durum.GONDERILDI,
            hata_metni="",
            alinma_zamani=None,
            gonderilme_zamani=simdi,
            guncelleme=simdi,
        )
    return True
