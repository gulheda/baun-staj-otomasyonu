"""Tanıtım için sentetik başvurular: öğrenci adımları gerçek görünümlerden geçer."""

import sqlite3
from datetime import date, timedelta
from io import BytesIO
from random import Random

from django.contrib.auth.hashers import make_password
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import CommandError
from django.db import transaction
from django.test import RequestFactory
from django.utils import timezone
from PIL import Image, ImageDraw

from staj_denetim.alanlar import Ek1Alanlari
from staj_denetim.kurallar.kase import KaseOkumasi
from staj_denetim.sentetik.gorseller import imza_goruntusu
from staj_denetim.sentetik.uretici import _alanlari_uret, _docx_doldur
from staj_denetim.sentetik.varyantlar import Varyant, donem_varyantlari, varyantlar
from staj_denetim.takvim import donem_staj_penceresi, is_gunleri

from . import talepler, views
from .belgeler import pdf_donustur
from .bot import sss_guncelle
from .denetim import isi_yurut
from .komisyon import _madde_kararlarini_kaydet
from .models import (
    Basvuru,
    Belge,
    Bildirim,
    BotSorusu,
    DenetimIsi,
    DenetimSonucu,
    HocaKontrolu,
    Kullanici,
    OtomatikIslem,
    Talep,
)

D = Basvuru.Durum
HEDEFLER = (
    [D.INCELEMEDE] * 6
    + [D.DUZELTME_BEKLIYOR] * 2
    + [D.ONAYLANDI] * 2
    + [D.BUROYA_GONDERILDI]
    + [D.STAJDA] * 5
    + [D.DEFTER_YUKLENDI] * 2
    + [D.TAMAMLANDI] * 3
    + [D.REDDEDILDI]
)
_ADLAR = ("Ada", "Deniz", "Ekin", "Umut", "Derya", "Evren", "Toprak")
_SOYADLAR = ("Örnek", "Deneme", "Kurgu", "Sınama")
_FIRMALAR = (
    "Örnek Yazılım",
    "Deneme Veri",
    "Kurgu Teknoloji",
    "Sınama Bilişim",
    "Taslak Sistem Atölyesi",
    "Varsayım Robotik",
)
# Dönem stajı (EK-1A) örnekleri: biri komisyonda, biri düzeltmede.
_DONEM_SIRALARI = (2, 7)
# EK-2 gereken (kamu dışı, ücretli, devlet katkılı) örnekler: biri komisyonda, biri düzeltmede.
_EK2_SIRALARI = (2, 7)
# W-39 örnekleri: eski Staj I beyanı (Yaz stajı 2), stajdaki raporlar, onaylıda tarih talebi.
_ESKI_STAJ1_SIRASI = 3
_ONAYLI_RAPOR_SIRASI, _ACIK_RAPOR_SIRASI, _TARIH_TALEBI_SIRASI = 12, 13, 9
# Uydurma ama algoritmaya uyan değerler (VKN, SGK 26 hane, TR IBAN mod-97).
_EK2_VERISI = {
    "dogum_tarihi": "2004-05-17",
    "vergi_no": "8612345677",  # 2-5 ile başlayan 10 hane telefon sanılıp maskelenir
    "vergi_dairesi": "Karesi",
    "sgk_sicil_no": "2.6201.01.01.0123456.034.10-99.000",
    "firma_adresi": "Örnek Mah. Deneme Sok. No: 1 Karesi / Balıkesir",
    "banka": "Örnek Bankası",
    "sube": "Merkez",
    "iban": "TR24 0012 3000 0000 0000 0045 67",
    "aylik_ucret": "9000",
}


def _donem_tarihleri(gunler: tuple[int, ...]) -> tuple[date, date] | None:
    """K-30'a hep uyan 20 staj günü: iki ay sonrasının ilk pazartesisinden başlar."""
    # shortcut: 01.03.2027'den itibaren pencereye sığmayabilir (bahar finalleri, eksik takvim);
    # o zaman None döner, örnek yaz stajı olur. 2027-28 takvimi eklenince dönem örneği geri gelir.
    bugun = timezone.localdate()
    yil, ay = divmod(bugun.month + 1, 12)
    ilk = date(bugun.year + yil, ay + 1, 1)
    ilk += timedelta(days=-ilk.weekday() % 7)
    son = is_gunleri(ilk, ilk + timedelta(days=90), False, staj_gunleri=gunler)[19]
    try:
        acilis, kapanis = donem_staj_penceresi(ilk)
    except KeyError:
        return None
    return (ilk, son) if kapanis and acilis <= ilk and son <= kapanis else None


def _uygun(basvuru: Basvuru) -> dict[str, str]:
    return dict.fromkeys(HocaKontrolu(basvuru=basvuru).maddeler, HocaKontrolu.Secim.UYGUN)


def tanitim_verisi_olustur(komisyon: Kullanici) -> int:
    """Eksik tanıtım başvurularını oluşturur, yeni oluşturulan sayısını döndürür."""
    yeni = 0
    for sira, hedef in enumerate(HEDEFLER, start=1):
        eposta = f"tanitim-{sira:02d}@ornek.test"
        # Hesap ve başvurusu aynı işlemde yazılır: hesap varsa başvuru da tamdır.
        if Kullanici.objects.filter(email=eposta).exists():
            continue
        with transaction.atomic():
            _basvuru_olustur(sira, eposta, hedef, komisyon)
        yeni += 1
    # Komisyonun yayımladığı SSS (veri göçü) sayılmaz: yalnız tanıtım öğrencilerinin soruları.
    if not BotSorusu.objects.filter(soran__email__startswith="tanitim-").exists():
        _bot_sorulari(komisyon)
    return yeni


S = BotSorusu.Durum
_EK1 = "ek1_denetim_kurallari.md"
# (öğrenci sırası, soru, yapay zekâ yanıtı, kaynak, durum, puan, komisyon yanıtı)
# Sıralar statik tanıtımda gezilen öğrencilerdir: her birinde "Sorularım" dolu görünür.
_BOT_SORULARI = (
    (2, "Cumartesi çalıştığım günler staj süresine sayılır mı?",
     "İşyeri cumartesi çalışıyorsa sayılır; başvuruda bunu beyan etmeniz yeterli. [1]",
     "staj_kurallari.md · Süre ve sayı", S.ONAYLANDI, 5, ""),
    (7, "EK-1'i firmaya ne zaman teslim etmeliyim?",
     "Staj başlamadan önce, olabildiğince erken. [1]",
     "staj_kurallari.md · Başvuru", S.DUZENLENDI, 3,
     "İmzalı EK-1'i staj başlangıcından en az 10 gün önce sisteme yükleyin."),
    (1, "Kaşe imzanın üstüne gelirse sorun olur mu?",
     "Kaşe ve imza kendi kutularında aranır; üst üste binmesi tek başına hata değildir. [1]",
     f"{_EK1} · Kaşe", S.BEKLIYOR, None, ""),
    (11, "Staj defterini kaç sayfa doldurmalıyım?",
     "Her iş günü için en az bir dolu sayfa olmalı. [1]",
     "diger_belgeler_analizi.md · Staj defteri", S.BEKLIYOR, None, ""),
    (12, "Staj yerimi değiştirebilir miyim?",
     "Evet, istediğiniz zaman değiştirebilirsiniz.",
     "diger_belgeler_analizi.md · Değişiklik", S.SILINDI, 1, ""),
    (19, "Staj-I kaç iş günü?",
     "Staj-I ve Staj-II 20'şer iş günüdür. [1]",
     "diger_belgeler_analizi.md · İş günü", S.ONAYLANDI, 4, ""),
)


def _bot_sorulari(komisyon: Kullanici) -> None:
    for sira, soru, yanit, kaynak, durum, puan, duzeltme in _BOT_SORULARI:
        soran = Kullanici.objects.filter(email=f"tanitim-{sira:02d}@ornek.test").first()
        if soran is None:
            continue
        BotSorusu.objects.create(
            soran=soran, soru=soru, yanit=yanit, kaynaklar=[kaynak], durum=durum, puan=puan,
            komisyon_yaniti=duzeltme, sss=durum in (S.ONAYLANDI, S.DUZENLENDI),
            inceleyen=None if durum == S.BEKLIYOR else komisyon,
        )
    try:
        sss_guncelle()  # canlı tanıtımda bot da bu yanıtları versin
    except (OSError, ValueError, sqlite3.Error):
        pass  # dizin yoksa SSS sayfası yine dolu; bot_dizinle sonra kurar


def _gonder(gorunum, ogrenci: Kullanici, basvuru: Basvuru, veri: dict[str, object]) -> None:
    istek = RequestFactory().post("/", veri)
    istek.user = ogrenci
    yanit = gorunum(istek, basvuru_id=basvuru.pk)
    if yanit.status_code != 302:
        raise CommandError(f"Tanıtım adımı reddedildi: {gorunum.__name__} ({yanit.status_code})")


def _yukle(ogrenci: Kullanici, basvuru: Basvuru, tur: str, pdf: bytes) -> None:
    dosya = SimpleUploadedFile(f"{tur.lower()}.pdf", pdf, content_type="application/pdf")
    _gonder(views.belge_yukle, ogrenci, basvuru, {"tur": tur, "dosya": dosya})


def _sayfalar(baslik: str, adet: int = 1, imza: Image.Image | None = None) -> bytes:
    sayfalar = []
    for no in range(1, adet + 1):
        sayfa = Image.new("RGB", (595, 842), "white")
        ImageDraw.Draw(sayfa).text((60, 60), f"SENTETIK {baslik} - sayfa {no}", fill="black")
        if imza:
            sayfa.paste(imza, (200, 600), imza)
        sayfalar.append(sayfa)
    cikti = BytesIO()
    sayfalar[0].save(cikti, "PDF", save_all=True, append_images=sayfalar[1:])
    return cikti.getvalue()


def _isi_yurut(basvuru: Basvuru, tur: str) -> None:
    # İşçinin yaptığını burada yap; işlem henüz kaydedilmediği için işçi bu işi göremez.
    is_ = DenetimIsi.objects.get(basvuru=basvuru, tur=tur)
    is_.durum, is_.deneme_sayisi, is_.alinma_zamani = DenetimIsi.Durum.CALISIYOR, 1, timezone.now()
    is_.save()
    isi_yurut(is_)
    if is_.durum != DenetimIsi.Durum.BITTI:
        is_.refresh_from_db()
        raise CommandError(f"{is_.get_tur_display()} yapılamadı: {is_.hata_metni}")


def _metin_pdf(sayfalar: list[list[str]]) -> bytes:
    """Metin katmanı olan küçük PDF (Helvetica, cp1252); yeni bağımlılık gerektirmez."""
    nesneler = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"",
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>",
    ]
    for satirlar in sayfalar:
        akis = b"BT /F 12 Tf 16 TL 60 780 Td " + b"".join(
            b"(%s) Tj T* " % s.encode("cp1252") for s in satirlar  # parantezsiz metin
        ) + b"ET"
        nesneler.append(
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Resources<</Font<</F 3 0 R>>>>"
            b"/Contents %d 0 R>>" % (len(nesneler) + 2)
        )
        nesneler.append(b"<</Length %d>>stream\n%s\nendstream" % (len(akis), akis))
    cocuklar = b" ".join(b"%d 0 R" % no for no in range(4, len(nesneler), 2))
    nesneler[1] = b"<</Type/Pages/Kids[%s]/Count %d>>" % (cocuklar, len(sayfalar))
    pdf, yerler = bytearray(b"%PDF-1.4\n"), []
    for no, nesne in enumerate(nesneler, start=1):
        yerler.append(len(pdf))
        pdf += b"%d 0 obj%s endobj\n" % (no, nesne)
    xref, adet = len(pdf), len(nesneler) + 1
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % adet
    pdf += b"".join(b"%010d 00000 n \n" % yer for yer in yerler)
    pdf += b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (adet, xref)
    return bytes(pdf)


def _bulgulu_defter(basvuru: Basvuru) -> bytes:
    """Ön kontrol örneği: bir iş gününün sayfası eksik."""
    gunler = is_gunleri(basvuru.baslangic_tarihi, basvuru.bitis_tarihi, False)
    del gunler[len(gunler) // 2]
    kapak = [
        "SENTETIK STAJ DEFTERI", basvuru.ogrenci.get_full_name(), basvuru.ogrenci.ogrenci_no
    ]
    return _metin_pdf([kapak] + [
        [f"{gun:%d.%m.%Y}", f"Sentetik staj notu {no}"] for no, gun in enumerate(gunler, start=1)
    ])


def _imzali_ek1(alan: Ek1Alanlari, varyant: Varyant, rastgele: Random) -> bytes:
    docx = BytesIO()
    _docx_doldur(alan, varyant, rastgele).save(docx)
    # Dönüştürücü yoksa yalnız imzalı bir yer tutucu sayfa yüklenir.
    return pdf_donustur(docx.getvalue()) or _sayfalar(
        alan.sag_ust_ibare or "EK-1", imza=imza_goruntusu(rastgele)
    )


def _basvuru_olustur(sira: int, eposta: str, hedef: str, komisyon: Kullanici) -> None:
    rastgele = Random(sira)
    ad = _ADLAR[(sira - 1) % len(_ADLAR)]
    soyad = _SOYADLAR[(sira - 1) // len(_ADLAR)]
    ogrenci = Kullanici.objects.create(
        email=eposta,
        first_name=ad,
        last_name=soyad,
        ogrenci_no=f"202313709{900 + sira}",
        password=make_password(None),
    )
    # Yaz stajları 1 ve 2 dağılır; takvim elverirse iki başvuru dönem stajıdır (K-29, EK-1A).
    tarihler = None
    if sira in _DONEM_SIRALARI:
        tarihler = _donem_tarihleri(donem_varyantlari[0].staj_gunleri)
    donem = tarihler is not None
    tur = (Basvuru.StajTuru.ZORUNLU_1, Basvuru.StajTuru.ZORUNLU_2)[sira % 3 == 0]
    basvuru = Basvuru.objects.create(
        ogrenci=ogrenci, staj_turu=Basvuru.StajTuru.DONEM if donem else tur,
        eski_staj1=sira == _ESKI_STAJ1_SIRASI and tur == Basvuru.StajTuru.ZORUNLU_2,
    )
    varyant = donem_varyantlari[0] if donem else varyantlar[0]
    ilk, son = tarihler or varyant.tarihler

    alan, _ = _alanlari_uret(varyant, rastgele)
    firma = _FIRMALAR[(sira - 1) % len(_FIRMALAR)]
    ek2 = sira in _EK2_SIRALARI
    alan = alan.model_copy(
        update={
            "ad_soyad": f"{ad} {soyad}",
            "ogrenci_no": ogrenci.ogrenci_no,
            "eposta": eposta,
            "firma_adi": firma,
            "baslangic": f"{ilk:%d.%m.%Y}",
            "bitis": f"{son:%d.%m.%Y}",
            # Sistemin ürettiği formdaki yazımla aynı olsun ("aynı nüsha" kontrolü).
            "muhendis_sayisi_alani": "2 (Bilgisayar)",
            "ucret": "E" if ek2 else alan.ucret,
            "yetkili_kasesi": KaseOkumasi(
                var=True, metin=f"{firma}\n{alan.yetkili_ad_soyad}\n{alan.yetkili_unvan}"
            ),
        }
    )
    ayni = (
        "ogrenci_no", "ad_soyad", "tc_kimlik", "uyruk", "eposta", "telefon", "firma_adi",
        "faaliyet_alani", "firma_telefonu", "firma_epostasi", "yurt_disi",
        "cumartesi", "ucret", "yetkili_ad_soyad", "yetkili_unvan", "yetkili_eposta",
        "yetkili_telefon",
    )
    _gonder(
        views.ek1_formu,
        ogrenci,
        basvuru,
        {name: getattr(alan, name) for name in ayni}
        | {
            "calisan_sayisi": alan.calisan_sayisi_deger,
            "muhendis_sayisi": alan.muhendis_sayisi_deger,
            "muhendis_alanlari": ["Bilgisayar"],
            "baslangic": ilk.isoformat(),
            "bitis": son.isoformat(),
            "islem": "olustur",
        }
        | ({"staj_gunleri": varyant.staj_gunleri, "ders_yok_beyani": "on"} if donem else {})
        | ({"kamu_kurumu": "H", "devlet_katkisi": "E"} if ek2 else {}),
    )
    _isi_yurut(basvuru, DenetimIsi.Tur.EK1_URETIM)
    _yukle(ogrenci, basvuru, Belge.Tur.EK1_IMZALI, _imzali_ek1(alan, varyant, rastgele))
    if ek2:
        _gonder(views.ek2_formu, ogrenci, basvuru, _EK2_VERISI)
        _isi_yurut(basvuru, DenetimIsi.Tur.EK2_URETIM)
        uretilen = basvuru.belgeler.get(tur=Belge.Tur.EK2_URETILEN, etkin=True)
        # Dönüştürücü yoksa üretilen DOCX'in yerine imzalı bir yer tutucu yüklenir.
        with uretilen.dosya.open("rb") as dosya:
            imzali = dosya.read()
        if not uretilen.ozgun_ad.endswith(".pdf"):
            imzali = _sayfalar("EK-2", 2, imza_goruntusu(rastgele))
        _yukle(ogrenci, basvuru, Belge.Tur.EK2_PDF, imzali)
    if donem:  # K-31: dönem stajında ders programı yüklenmeden gönderilemez
        _yukle(ogrenci, basvuru, Belge.Tur.DERS_PROGRAMI, _sayfalar("DERS PROGRAMI"))
    _gonder(views.basvuru_gonder, ogrenci, basvuru, {"aydinlatma_okundu": "on"})
    _ilerlet(
        basvuru.pk, ogrenci, hedef, komisyon,
        bulgulu=hedef == D.DEFTER_YUKLENDI and sira == HEDEFLER.index(hedef) + 1,
    )
    _talepler(sira, ogrenci, basvuru, komisyon)
    # Uydurma adreslere (ve komisyona) tanıtım e-postası gönderilmesin.
    Bildirim.objects.filter(basvuru=basvuru).update(durum=Bildirim.Durum.IPTAL)


def _talepler(sira: int, ogrenci: Kullanici, basvuru: Basvuru, komisyon: Kullanici) -> None:
    """Talepler de öğrencinin gerçek formundan açılır; biri komisyonca onaylanmış rapordur."""
    if sira == _TARIH_TALEBI_SIRASI:
        _gonder(talepler.talep_ac, ogrenci, basvuru, {
            "tur": Talep.Tur.TARIH,
            "gerekce": "İşyeri başlangıcı bir hafta ertelemek istiyor; yazısı ekte.",
            "dosya": SimpleUploadedFile("yazi.pdf", _sayfalar("ISYERI YAZISI")),
        })
    if sira in (_ONAYLI_RAPOR_SIRASI, _ACIK_RAPOR_SIRASI):
        bugun = timezone.localdate()
        _gonder(talepler.rapor_bildir, ogrenci, basvuru, {
            "rapor_baslangic": (bugun - timedelta(days=4)).isoformat(),
            "rapor_bitis": (bugun - timedelta(days=2)).isoformat(),
            "dosya": SimpleUploadedFile("rapor.pdf", _sayfalar("SAGLIK RAPORU")),
        })
    if sira == _ONAYLI_RAPOR_SIRASI:
        Talep.objects.filter(basvuru=basvuru).update(
            durum=Talep.Durum.KABUL, karar_veren=komisyon, karar_zamani=timezone.now()
        )


def _ilerlet(
    basvuru_id: int, ogrenci: Kullanici, hedef: str, komisyon: Kullanici, *, bulgulu: bool
) -> None:
    def guncel() -> Basvuru:
        return Basvuru.objects.get(pk=basvuru_id)

    def gec(adim: str, yapan: object = komisyon, **ek: object) -> None:
        basvuru = guncel()
        getattr(basvuru, adim)(yapan, **ek)
        basvuru.save(update_fields=["durum"])

    if hedef == D.INCELEMEDE:
        return
    basvuru = guncel()
    if hedef == D.REDDEDILDI:
        basvuru.reddet(
            komisyon, not_metni="İşyerinde bilgisayar ya da yazılım mühendisi bulunmuyor."
        )
        basvuru.save(update_fields=["durum", "ret_gerekcesi"])
        return
    if hedef == D.DUZELTME_BEKLIYOR:
        # Komisyon ekranındaki gibi: not hoca kontrolüne yazılır, öğrenci ekranında tam görünür.
        kontrol = HocaKontrolu(
            basvuru=basvuru,
            inceleme_id=basvuru.guncel_inceleme_id(),
            yapan=komisyon,
            **_uygun(basvuru),
        )
        kontrol.firma_kasesi = HocaKontrolu.Secim.UYGUN_DEGIL
        kontrol.duzeltme_notu = kontrol.duzeltme_metni(
            "Firma kaşesi okunmuyor, imzalı nüshayı yeniden yükleyin."
        )
        kontrol.save()
        kontrol.reddedilen_nushalari_dusur()  # komisyon ekranındaki gibi
        gec("duzeltme_iste", not_metni=kontrol.duzeltme_notu)
        return

    kontrol = HocaKontrolu.objects.create(
        basvuru=basvuru,
        inceleme_id=basvuru.guncel_inceleme_id(),
        yapan=komisyon,
        **_uygun(basvuru),
    )
    _madde_kararlarini_kaydet(
        kontrol, DenetimSonucu.objects.filter(belge__basvuru=basvuru).order_by("-pk").first()
    )
    gec("onayla")
    if hedef == D.ONAYLANDI:
        return
    gec("buroya_gonder")
    if hedef == D.BUROYA_GONDERILDI:
        return
    _yukle(ogrenci, guncel(), Belge.Tur.KABUL_BELGESI, _sayfalar("KABUL BELGESI"))
    if guncel().durum == D.KABUL_BELGESI_YUKLENDI:  # başlangıcı geçmişse yükleme başlatır (K2)
        gec("staji_baslat", OtomatikIslem.IS_AKISI)
    if hedef == D.STAJDA:
        # Form yalnız türün penceresini kabul eder; "şu an stajda" görünsün diye kaydırılır.
        bugun = timezone.localdate()
        ilk, son = bugun - timedelta(days=10), bugun + timedelta(days=17)
        basvuru = guncel()
        basvuru.baslangic_tarihi, basvuru.bitis_tarihi = ilk, son
        basvuru.save(update_fields=["baslangic_tarihi", "bitis_tarihi"])
        kayit = basvuru.ek1_formu
        kayit.baslangic, kayit.bitis = ilk, son
        kayit.save(update_fields=["baslangic", "bitis"])
        return
    basvuru = guncel()
    defter = _bulgulu_defter(basvuru) if bulgulu else _sayfalar("STAJ DEFTERI", 3)
    _yukle(ogrenci, basvuru, Belge.Tur.DEFTER, defter)
    if hedef == D.DEFTER_YUKLENDI:
        return
    gec("defteri_onayla")
    basvuru = guncel()
    basvuru.sicil_fisini_isaretle(komisyon)
    gec("tamamla")
