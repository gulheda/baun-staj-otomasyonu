"""Öğrenci ekranı (w19): başvurunun gerçek durumundan tek iş, tek düğme ve masadaki dosya.

Yalnız gösterim: yeni iş akışı ya da kural yok. Düğmeler mevcut form ve uç noktalara gider;
bekleme süresi ya da teslim tarihi uydurulmaz (kurallarda kesin süre yok);
yalnız kayıtlı tarihler gösterilir.
"""

import re

from django.conf import settings
from django.urls import reverse
from django.utils import formats, timezone
from django_fsm import can_proceed

from .ek2 import ek2_eksigi
from .forms import _DOSYA_KURALLARI
from .komisyon import _ust_kagit
from .models import (
    EK2_ENGELLER,
    STAJ_BURO_EPOSTA,
    Basvuru,
    Belge,
    DenetimIsi,
    HocaKontrolu,
    Talep,
)
from .templatetags.arayuz import _TAMAMLANAN, adimlar

D = Basvuru.Durum
_BEKLE = "Şu an senin yapacağın bir şey yok"
# Öğrencinin işi yokken dev başlık işin kimde olduğunu söyler; açıklama ayrıntıyı verir.
_SIRA = {
    D.ON_KONTROLDE: "Sıra ön kontrolde.",
    D.INCELEMEDE: "Sıra komisyonda.",
    D.ONAYLANDI: "Başvurun onaylandı.",
    D.KABUL_BELGESI_YUKLENDI: "Stajına az kaldı.",
    D.DEFTER_YUKLENDI: "Sıra komisyonda.",
    D.SICIL_YUKLENDI: "Sıra sicil fişinde.",
}
# Başlıkta pembe yazılan kısım; listede yoksa son kelime.
_VURGU = {
    "Sıra ön kontrolde.": "ön kontrolde.",
    "Stajına az kaldı.": "az kaldı.",
    "Sıra sicil fişinde.": "sicil fişinde.",
    "Komisyon bir düzeltme istedi": "düzeltme",
    "Komisyon defterinde düzeltme istedi": "düzeltme",
    "Başvurunu yeniden gönder": "yeniden gönder",
    "EK-1'ini imzalat ve yükle": "imzalat ve yükle",
    "Sırada kabul belgen var": "kabul belgen",
    "Sırada staj defterin var": "staj defterin",
    "Sırada EK-2 var": "EK-2",
    "Ders programını yükle": "yükle",
    "Başvurun reddedildi": "reddedildi",
    "Başvurun iptal edildi": "iptal edildi",
    "EK-2'yi imzalat ve yükle": "imzalat ve yükle",
}

# Yüklenen belge masada hangi kâğıt olur (alttan üste sıra).
_KAGITLAR = (
    ("ek1", (Belge.Tur.EK1_URETILEN, Belge.Tur.EK1_PDF)),
    ("imzali", (Belge.Tur.EK1_IMZALI,)),
    ("kabul", (Belge.Tur.KABUL_BELGESI,)),
    ("defter", (Belge.Tur.DEFTER,)),
)
_YENI_KAGIT = {
    Belge.Tur.EK1_IMZALI: "imzali",
    Belge.Tur.KABUL_BELGESI: "kabul",
    Belge.Tur.DEFTER: "defter",
}


_EK1A_EKLERI = {"'ini": "'nı", "'in": "'n", "'i": "'yı", "": ""}


def _ek1a(deger: object) -> object:
    """Dönem stajında metinlerdeki EK-1'i, Türkçe ekiyle birlikte EK-1A yapar."""
    if isinstance(deger, str):
        return re.sub(
            r"EK-1(?![A0-9])('ini|'in|'i)?",
            lambda m: "EK-1A" + _EK1A_EKLERI[m.group(1) or ""],
            deger,
        )
    if isinstance(deger, dict):
        return {anahtar: _ek1a(deger_) for anahtar, deger_ in deger.items()}
    if isinstance(deger, list):
        return [_ek1a(oge) for oge in deger]
    return deger


def _gun(an: object) -> str:
    if an is None:
        return ""
    if hasattr(an, "hour"):
        an = timezone.localtime(an)
    return formats.date_format(an, "j F Y")


def _yukle(basvuru: Basvuru, tur: str, etiket: str, basari: str) -> dict[str, object]:
    uzanti, _, sinir_mb = _DOSYA_KURALLARI[tur]
    tur_adi = uzanti[1:].upper()
    ipucu = f"{tur_adi} · en çok {sinir_mb} MB"
    if tur == Belge.Tur.DEFTER:
        ipucu += f" · en çok {settings.DEFTER_AZAMI_SAYFA} sayfa"
    return {
        "tur": "yukle",
        "belge_turu": tur,
        "belge_adi": Belge.Tur(tur).label,
        "etiket": etiket,
        "adres": reverse("belge_yukle", args=[basvuru.pk]),
        "uzanti": uzanti,
        "tur_adi": tur_adi,
        "sinir_mb": sinir_mb,
        "ipucu": ipucu,
        "basari": basari,
    }


def _baglanti(etiket: str, adres: str, ipucu: str = "") -> dict[str, object]:
    return {"tur": "baglanti", "etiket": etiket, "adres": adres, "ipucu": ipucu}


def _gonder(etiket: str) -> dict[str, object]:
    return {"tur": "gonder", "etiket": etiket}


def _ek1_isi(
    basvuru: Basvuru, belgeler: dict, uretim: DenetimIsi | None, duzeltme_ani
) -> dict:
    """Taslak ve düzeltme durumunda öğrencinin EK-1 (ve K-35: EK-2) ile ilgili sıradaki işi."""
    duzeltme = basvuru.durum == D.DUZELTME_BEKLIYOR
    if basvuru.model_akisi:
        ek1ler = [belgeler.get(t) for t in (Belge.Tur.EK1_PDF, Belge.Tur.EK1_EXCEL)]
        hazir = all(ek1ler) and (
            not duzeltme
            or any(b.yukleme_zamani > duzeltme_ani for b in ek1ler if duzeltme_ani)
        ) and not (EK2_ENGELLER and ek2_eksigi(basvuru, belgeler))
        if hazir:
            return {
                "baslik": "Başvurunu yeniden gönder" if duzeltme else "Başvurunu gönder",
                "eylem": _gonder("Yeniden gönder" if duzeltme else "Başvuruyu gönder"),
            }
        yer = "Düzeltilmiş EK-1 PDF ve Excel" if duzeltme else "EK-1 PDF ve EK-1 Excel"
        if basvuru.ek2_gerekli:
            yer += " ile imzalı EK-2"
        return {
            "baslik": "EK-1 dosyalarını yükle",
            "aciklama": f"{yer} dosyalarını yükle.",
            "eylem": _baglanti("Belge yükleme bölümüne git", "#belge-yukle"),
            "hayalet": "EK-1",
        }
    form_adresi = reverse("ek1_formu", args=[basvuru.pk])
    uretilen = belgeler.get(Belge.Tur.EK1_URETILEN)
    imzali = belgeler.get(Belge.Tur.EK1_IMZALI)
    if uretim and uretim.durum in (DenetimIsi.Durum.BEKLIYOR, DenetimIsi.Durum.CALISIYOR):
        return {
            "baslik": "EK-1'in hazırlanıyor",
            "aciklama": "Hazır olunca sayfa kendiliğinden yenilenir.",
            "yenile": True,
        }
    if uretim and uretim.durum == DenetimIsi.Durum.HATA and not uretilen:
        return {
            "baslik": "EK-1 oluşturulamadı",
            "aciklama": "Formu açıp yeniden dene.",
            "eylem": _baglanti("EK-1 formunu aç", form_adresi),
        }
    if not hasattr(basvuru, "ek1_formu"):
        return {
            "baslik": "Önce EK-1 formunu doldur",
            "aciklama": "Staj yerini, tarihleri ve yetkiliyi yaz.",
            "eylem": _baglanti("EK-1 formunu doldur", form_adresi),
            "hayalet": "EK-1",
        }
    if not uretilen:
        return {
            "baslik": "EK-1 formunu düzelt" if duzeltme else "EK-1 formunu tamamla",
            "aciklama": "Kontrol et, sonra EK-1'i oluştur.",
            "eylem": _baglanti(
                "EK-1 formunu düzelt" if duzeltme else "EK-1 formuna devam et", form_adresi
            ),
            "hayalet": "EK-1",
        }
    # K-39 (H1): EK-1 alanı değişince imzalı nüsha düşer (views._form_degisti); değişmediyse
    # düzeltmede de eski nüsha geçerlidir. Başvuru sayfasındaki gönderimle aynı kural.
    imzali_hazir = imzali is not None
    if imzali_hazir and EK2_ENGELLER and ek2_eksigi(basvuru, belgeler):
        return _ek2_isi(basvuru, belgeler)
    if imzali_hazir and basvuru.yalniz_staj_kaldi and not basvuru.donem_staji and (
        Belge.Tur.DERS_PROGRAMI not in belgeler
    ):
        # K-39 eki: aynı belge türü; komisyon transkripte elle bakar.
        return {
            "baslik": "Transkriptini yükle",
            "aciklama": "Yalnız stajının kaldığını komisyon transkriptten görür.",
            "eylem": _yukle(
                basvuru, Belge.Tur.DERS_PROGRAMI, "Transkripti yükle", "Transkriptin alındı."
            ),
            "hayalet": "Transkript",
        }
    if imzali_hazir and basvuru.donem_staji and Belge.Tur.DERS_PROGRAMI not in belgeler:
        return {
            "baslik": "Ders programını yükle",
            "aciklama": "Mezunsan transkriptini yükle; komisyon elle bakar.",
            "eylem": _yukle(
                basvuru, Belge.Tur.DERS_PROGRAMI, "Ders programını yükle",
                "Ders programın alındı.",
            ),
            "hayalet": "Ders programı",
        }
    if imzali_hazir:
        eylem = _gonder("Yeniden gönder" if duzeltme else "Başvuruyu gönder")
        if duzeltme:
            eylem["ikinci"] = [
                _baglanti("Yeni imzalı nüsha yükle", "#belge-yukle"),
                _baglanti("EK-1'i indir", reverse("belge_indir", args=[uretilen.pk])),
                _baglanti("Formu düzelt", form_adresi),
            ]
        return {
            "baslik": "Başvurunu yeniden gönder" if duzeltme else "Başvurunu gönder",
            "aciklama": "Aydınlatma metnini okuduğunu işaretle ve gönder.",
            "eylem": eylem,
        }
    eylem = _yukle(
        basvuru,
        Belge.Tur.EK1_IMZALI,
        "Yeni imzalı nüshayı yükle" if duzeltme else "İmzalı EK-1'i yükle",
        "İmzalı EK-1'in alındı.",
    )
    docx = uretilen.ozgun_ad.lower().endswith(".docx")
    eylem["ikinci"] = [
        _baglanti(
            "EK-1'i indir (DOCX)" if docx else "EK-1'i indir",
            reverse("belge_indir", args=[uretilen.pk]),
        )
    ]
    if duzeltme:
        eylem["ikinci"].append(_baglanti("Formu düzelt", form_adresi))
    return {
        "baslik": "EK-1'ini imzalat ve yükle",
        "aciklama": "İndir, onay tarihini yazıp imzala, işyerine imzalat ve kaşelet.",
        "docx": docx,
        "eylem": eylem,
        "hayalet": "İmzalı EK-1",
    }


def _ek2_isi(basvuru: Basvuru, belgeler: dict) -> dict:
    """EK2_ENGELLER açıkken (eski K-35): imzalı EK-1'den sonra EK-2 doldurulup imzalı yüklenir."""
    form_adresi = reverse("ek2_formu", args=[basvuru.pk])
    uretilen = belgeler.get(Belge.Tur.EK2_URETILEN)
    uretim = (
        DenetimIsi.objects.filter(basvuru=basvuru, tur=DenetimIsi.Tur.EK2_URETIM)
        .order_by("-pk")
        .first()
    )
    if uretim and uretim.durum in (DenetimIsi.Durum.BEKLIYOR, DenetimIsi.Durum.CALISIYOR):
        return {
            "baslik": "EK-2 hazırlanıyor",
            "aciklama": "Hazır olunca sayfa kendiliğinden yenilenir.",
            "yenile": True,
            "hayalet": "EK-2",
        }
    if uretim and uretim.durum == DenetimIsi.Durum.HATA and not uretilen:
        return {
            "baslik": "EK-2 oluşturulamadı",
            "aciklama": "Formu açıp yeniden dene.",
            "eylem": _baglanti("EK-2 formunu aç", form_adresi),
            "hayalet": "EK-2",
        }
    if not uretilen:
        return {
            "baslik": "Sırada EK-2 var",
            "aciklama": "Firma ve banka bilgilerini yaz.",
            "eylem": _baglanti("EK-2 formunu doldur", form_adresi),
            "hayalet": "EK-2",
        }
    eylem = _yukle(basvuru, Belge.Tur.EK2_PDF, "İmzalı EK-2'yi yükle", "İmzalı EK-2'n alındı.")
    eylem["ikinci"] = [
        _baglanti("EK-2'yi indir", reverse("belge_indir", args=[uretilen.pk])),
        _baglanti("EK-2 formu", form_adresi),
    ]
    return {
        "baslik": "EK-2'yi imzalat ve yükle",
        "aciklama": "İndir, imzala, işyerine imzalat ve kaşelet.",
        "eylem": eylem,
        "hayalet": "İmzalı EK-2",
    }


DEGISIKLIK_NOTU = "Formu yeni bilgilerle düzelt, imzalatıp yükle ve yeniden gönder."


def _son_karar_notu(basvuru: Basvuru, tur: str) -> str:
    talep = basvuru.talepler.filter(tur=tur, durum=Talep.Durum.KABUL).first()
    return talep.karar_notu if talep else ""


def _talep_satiri(basvuru: Basvuru) -> dict[str, object] | None:
    """Tek satır: açık ya da son talebin durumu ve açılabilecek talep bağlantıları."""
    talepler = list(basvuru.talepler.all()[:10])
    acik = [t for t in talepler if t.durum == Talep.Durum.BEKLIYOR]
    parcalar = [f"{t.get_tur_display()} komisyonda." for t in acik]
    if not acik and talepler:
        son = talepler[0]
        parcalar.append(f"Son talep: {son.get_tur_display()} · {son.get_durum_display()}.")
    baglantilar = []
    if basvuru.durum in Basvuru.TALEP_DURUMLARI and not any(t.tur != Talep.Tur.RAPOR for t in acik):
        baglantilar.append(
            _baglanti("Değişiklik ya da iptal iste", reverse("talep_ac", args=[basvuru.pk]))
        )
    if basvuru.durum == D.STAJDA and not any(t.tur == Talep.Tur.RAPOR for t in acik):
        baglantilar.append(
            _baglanti("Sağlık raporu bildir", reverse("rapor_bildir", args=[basvuru.pk]))
        )
    if not (parcalar or baglantilar):
        return None
    return {"etiket": " ".join(parcalar), "baglantilar": baglantilar}


def _adim_tarihleri(basvuru: Basvuru, ilerleme: dict) -> None:
    """Tamamlanan her adıma, o adımın ilk tamamlandığı kayıtlı tarihi ekler."""
    tarihler: dict[int, object] = {}
    for durum, an in basvuru.history.order_by("history_date", "pk").values_list(
        "durum", "history_date"
    ):
        for i in range(_TAMAMLANAN.get(durum, 0)):
            tarihler.setdefault(i, an)
    for i, adim in enumerate(ilerleme["liste"]):
        if adim["hal"] == "bitti":
            adim["tarih"] = _gun(tarihler.get(i))


def _tarih_satiri(basvuru: Basvuru) -> str:
    """Tek ikincil satır: kayıtlı başlangıç (stajdaysa bitiş) ve ona kalan gün."""
    bas, bit = basvuru.baslangic_tarihi, basvuru.bitis_tarihi
    bugun = timezone.localdate()
    if bas and bugun < bas:
        return f"Başlangıç {formats.date_format(bas, 'j F')} · {(bas - bugun).days} gün kaldı"
    if bas and bit and bugun <= bit:
        return f"Bitiş {formats.date_format(bit, 'j F')} · {(bit - bugun).days} gün kaldı"
    return ""


def ogrenci_masasi(basvuru: Basvuru, hoca_kontrolu: object = None) -> dict[str, object]:
    """Öğrenci ekranının üst bölümü: adım, başlık, açıklama, eylem ve 3B sahne."""
    belgeler = {b.tur: b for b in basvuru.belgeler.filter(etkin=True).order_by("pk")}
    uretim = (
        DenetimIsi.objects.filter(basvuru=basvuru, tur=DenetimIsi.Tur.EK1_URETIM)
        .order_by("-pk")
        .first()
    )
    durum = basvuru.durum
    ilerleme = adimlar(basvuru)
    _adim_tarihleri(basvuru, ilerleme)
    masa: dict[str, object] = {
        "baslik": _BEKLE,
        "aciklama": "",
        "eylem": None,
        "hayalet": None,
        "yenile": False,
    }
    if durum in (D.TASLAK, D.DUZELTME_BEKLIYOR):
        duzeltme_ani = None
        if durum == D.DUZELTME_BEKLIYOR:
            masa["baslik"] = "Komisyon bir düzeltme istedi"
            # Geçiş satırı: bu durumda yapılan sonraki kayıtlar anı ileri kaydırmasın.
            duzeltme_ani = (
                basvuru.history.filter(
                    durum=D.DUZELTME_BEKLIYOR,
                    history_change_reason__contains=f"→ {D.DUZELTME_BEKLIYOR}",
                )
                .values_list("history_date", flat=True)
                .first()
            )
            notu = getattr(hoca_kontrolu, "duzeltme_notu", "")
            # Kabul edilen tarih/işyeri değişikliği de başvuruyu düzeltmeye döndürür.
            degisiklik = basvuru.talepler.filter(
                durum=Talep.Durum.KABUL, tur__in=(Talep.Tur.TARIH, Talep.Tur.ISYERI)
            ).first()
            if degisiklik and (
                hoca_kontrolu is None or degisiklik.karar_zamani > hoca_kontrolu.olusturma
            ):
                masa["not_kim"] = f"{degisiklik.get_tur_display()} kabul edildi"
                masa["not_metni"] = degisiklik.karar_notu or DEGISIKLIK_NOTU
            elif notu:
                masa["not_kim"] = "Komisyonun notu"
                # Kayıtlı notun sonundaki uzun kural adları yerine kısa adlar (Kaşe, Onay tarihi…).
                masa["not_metni"] = notu.split("\n\nUygun bulunmayan kontroller:")[0]
                masa["not_maddeler"] = [
                    HocaKontrolu.KISA_ADLAR[alan] for alan in hoca_kontrolu.maddeler
                    if getattr(hoca_kontrolu, alan) == HocaKontrolu.Secim.UYGUN_DEGIL
                ]
            else:
                masa["aciklama"] = "Düzeltilecek yerler e-postanda ve kontrol sonuçlarında."
        is_ = _ek1_isi(basvuru, belgeler, uretim, duzeltme_ani)
        if durum == D.DUZELTME_BEKLIYOR:
            # Başlık "düzeltme istedi" kalır; eylem varsa açıklamanın yerini not alır.
            is_.pop("baslik", None)
            if is_.get("eylem"):
                is_.pop("aciklama", None)
        masa.update(is_)
    elif durum == D.ON_KONTROLDE:
        ek1 = belgeler.get(Belge.Tur.EK1_PDF)
        son_is = ek1.denetim_isleri.order_by("-pk").first() if ek1 else None
        if son_is and son_is.durum == DenetimIsi.Durum.HATA:
            masa["aciklama"] = "Ön kontrol tamamlanamadı; komisyon yeniden başlatabilir."
        else:
            masa["aciklama"] = "Sonuç burada görünecek."
            masa["yenile"] = True
    elif durum == D.INCELEMEDE:
        masa["aciklama"] = "Sonuç e-postayla gelir, burada da görünür."
    elif durum == D.ONAYLANDI:
        masa["aciklama"] = "Islak imzalı aslı sekreterliğe ver; dosyan büroya gidecek."
    elif durum == D.BUROYA_GONDERILDI:
        masa["baslik"] = "Sırada kabul belgen var"
        masa["aciklama"] = "İşyerinden aldığın imzalı kabul belgesini yükle."
        masa["eylem"] = _yukle(
            basvuru, Belge.Tur.KABUL_BELGESI, "Kabul belgesini yükle", "Kabul belgen alındı."
        )
        masa["hayalet"] = "Kabul belgesi"
    elif durum == D.KABUL_BELGESI_YUKLENDI:
        masa["aciklama"] = "Başlangıç günü işyerinde ol."
    elif durum == D.STAJDA:
        bitis = basvuru.bitis_tarihi
        bitti = bitis is not None and bitis < timezone.localdate()
        masa["baslik"] = "Sırada staj defterin var" if bitti else "Stajın sürüyor"
        masa["aciklama"] = (
            # K-38 teslim süresi (uydurma değil; kural metninde "Teslim süresi").
            "Defterini staj bittikten sonraki 30 gün dolmadan yükle."
            if basvuru.donem_staji
            else "Defterini güz yarıyılı başladıktan sonraki 30 gün dolmadan yükle."
        )
        masa["eylem"] = _yukle(
            basvuru, Belge.Tur.DEFTER, "Defteri yükle", "Staj defterin alındı."
        )
        masa["hayalet"] = "Staj defteri"
    elif durum == D.DEFTER_YUKLENDI:
        masa["aciklama"] = "Komisyon defterini okuyor; sonuç burada görünür."
    elif durum == D.DEFTER_DUZELTME:
        masa["baslik"] = "Komisyon defterinde düzeltme istedi"
        masa["aciklama"] = "Notlardaki sayfaları düzelt, defterin tamamını yeniden yükle."
        masa["eylem"] = _yukle(
            basvuru, Belge.Tur.DEFTER, "Düzeltilmiş defteri yükle",
            "Düzeltilmiş defterin alındı.",
        )
        defter = belgeler.get(Belge.Tur.DEFTER)
        masa["defter_notlari"] = defter.sayfa_notlari.all() if defter else ()
    elif durum == D.SICIL_YUKLENDI:
        masa["aciklama"] = "Sicil fişi kapalı, kaşeli zarfla bölüme ulaşınca staj tamamlanır."
    elif durum in (D.TAMAMLANDI, D.AKTARILDI):
        masa["baslik"] = "Stajın tamamlandı"
        masa["aciklama"] = ""
    elif durum in (D.REDDEDILDI, D.IPTAL):
        ret = durum == D.REDDEDILDI
        masa["baslik"] = "Başvurun reddedildi" if ret else "Başvurun iptal edildi"
        masa["aciklama"] = "Aynı staj için yeni başvuru açabilirsin."
        notu = basvuru.ret_gerekcesi or ("" if ret else _son_karar_notu(basvuru, Talep.Tur.IPTAL))
        if notu:
            masa["not_kim"], masa["not_metni"] = "Komisyonun gerekçesi", notu
        masa["eylem"] = _baglanti("Yeni başvuru aç", reverse("basvuru_yeni"))

    masa["geri_cek"] = can_proceed(basvuru.geri_cek)
    masa["talep"] = _talep_satiri(basvuru)
    kapali = durum in (D.REDDEDILDI, D.IPTAL)
    masa["tamamlanacak"] = 0 if kapali else basvuru.tamamlanacak_gun

    # Masanın asıl işi zaten EK-2 ise ayrıca satır gösterilmez.
    if basvuru.ek2_gerekli and masa["hayalet"] not in ("EK-2", "İmzalı EK-2"):
        # Tek satır: EK-2 durumu ve varsa bağlantılar.
        baglantilar = []
        if basvuru.ek2_acik:
            baglantilar.append(_baglanti("EK-2 formu", reverse("ek2_formu", args=[basvuru.pk])))
        if ek2 := belgeler.get(Belge.Tur.EK2_URETILEN):
            baglantilar.append(_baglanti("EK-2'yi indir", reverse("belge_indir", args=[ek2.pk])))
        hazirlaniyor = DenetimIsi.objects.filter(
            basvuru=basvuru,
            tur=DenetimIsi.Tur.EK2_URETIM,
            durum__in=(DenetimIsi.Durum.BEKLIYOR, DenetimIsi.Durum.CALISIYOR),
        ).exists()
        if hazirlaniyor:  # W-41 UX1: hazır olunca indirme bağlantısı kendiliğinden gelir
            etiket = "EK-2 hazırlanıyor; sayfa kendiliğinden yenilenir."
            masa["yenile"] = True
        elif EK2_ENGELLER:
            etiket = "EK-2 eksik" if ek2_eksigi(basvuru, belgeler) else "EK-2 yüklendi"
        else:  # K-38: onayı beklemez, staj bitince e-postayla gider.
            etiket = f"EK-2'yi staj bitince dekontla {STAJ_BURO_EPOSTA} adresine gönder."
        masa["ek2"] = {"etiket": etiket, "baglantilar": baglantilar}
    elif basvuru.devlet_katkisi_sorulmadi:
        masa["ek2"] = {
            "etiket": "İşyeri ücretin bir kısmını devletten isteyecek mi?",
            "soru": reverse("devlet_katkisi", args=[basvuru.pk]),
        }

    if masa["baslik"] == _BEKLE:
        masa["baslik"] = _SIRA.get(durum, _BEKLE)
    masa["vurgu"] = _VURGU.get(masa["baslik"], masa["baslik"].split()[-1])
    masa["tarih_satiri"] = _tarih_satiri(basvuru)
    eylem = masa["eylem"]
    yukleme = eylem["belge_turu"] if eylem and eylem["tur"] == "yukle" else None
    biten = ilerleme["biten"]
    masa.update(
        {
            "adim": min(biten + 1, ilerleme["toplam"]),
            "adim_adi": basvuru.get_durum_display()
            if ilerleme["kapali"]
            else ilerleme["liste"][min(biten, ilerleme["toplam"] - 1)]["ad"],
            "toplam": ilerleme["toplam"],
            "ilerleme": ilerleme,
            "sorun": ilerleme["sorun"],
            "sahne": {
                "kagitlar": [ad for ad, turler in _KAGITLAR if any(t in belgeler for t in turler)],
                "hayalet": masa["hayalet"],
                "yapiskan": durum in (D.DUZELTME_BEKLIYOR, D.DEFTER_DUZELTME),
                "yeni": _YENI_KAGIT.get(yukleme),
                "ek1": _ust_kagit(basvuru),
                "etiket": {"no": basvuru.evrak_no},
            },
        }
    )
    masa["sahne"]["etiket"]["ad"] = masa["sahne"]["ek1"]["ad"]
    if not basvuru.donem_staji:
        return masa
    # Yalnız sistemin sabit metinleri: hocanın notu ve formdaki ad/firma gibi kullanıcı metinleri
    # olduğu gibi kalır.
    korunan = {"not_metni", "sahne", "defter_notlari"}
    masa = {k: v if k in korunan else _ek1a(v) for k, v in masa.items()}
    masa["sahne"]["hayalet"] = _ek1a(masa["sahne"]["hayalet"])
    return masa
