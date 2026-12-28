"""Öğrenci ekranı (w19): başvurunun gerçek durumundan tek iş, tek düğme ve masadaki dosya.

Yalnız gösterim: yeni iş akışı ya da kural yok. Düğmeler mevcut form ve uç noktalara gider;
bekleme süresi ya da teslim tarihi uydurulmaz (kurallarda kesin süre yok);
yalnız kayıtlı tarihler gösterilir.
"""

import re

from django.conf import settings
from django.urls import reverse
from django.utils import formats, timezone

from .forms import _DOSYA_KURALLARI
from .komisyon import _ust_kagit
from .models import Basvuru, Belge, DenetimIsi
from .templatetags.arayuz import _TAMAMLANAN, adimlar, is_gunu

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
}

_DURUM_CUMLESI = {
    D.TASLAK: "Başvurun henüz gönderilmedi",
    D.ON_KONTROLDE: "EK-1'in ön kontrolde",
    D.DUZELTME_BEKLIYOR: "Komisyon düzeltme istedi",
    D.INCELEMEDE: "EK-1'in komisyonda",
    D.ONAYLANDI: "Başvurun onaylandı",
    D.BUROYA_GONDERILDI: "Başvurun staj bürosuna gönderildi",
    D.KABUL_BELGESI_YUKLENDI: "Kabul belgen alındı",
    D.STAJDA: "Stajdasın",
    D.DEFTER_YUKLENDI: "Staj defterin komisyonda",
    D.DEFTER_DUZELTME: "Komisyon defterinde düzeltme istedi",
    D.SICIL_YUKLENDI: "Staj defterin onaylandı",
    D.TAMAMLANDI: "Stajın tamamlandı",
    D.AKTARILDI: "Stajın tamamlandı",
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
    ipucu = f"Yalnız {tur_adi} · en çok {sinir_mb} MB"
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


def _ek1_isi(basvuru: Basvuru, belgeler: dict, uretim: DenetimIsi | None, duzeltme_ani) -> dict:
    """Taslak ve düzeltme durumunda öğrencinin EK-1 ile ilgili sıradaki işi."""
    duzeltme = basvuru.durum == D.DUZELTME_BEKLIYOR
    if basvuru.model_akisi:
        ek1ler = [belgeler.get(t) for t in (Belge.Tur.EK1_PDF, Belge.Tur.EK1_EXCEL)]
        hazir = all(ek1ler) and (
            not duzeltme
            or any(b.yukleme_zamani > duzeltme_ani for b in ek1ler if duzeltme_ani)
        )
        if hazir:
            return {
                "baslik": "Başvurunu yeniden gönder" if duzeltme else "Başvurunu gönder",
                "eylem": _gonder("Yeniden gönder" if duzeltme else "Başvuruyu gönder"),
            }
        yer = "Düzeltilmiş EK-1 PDF ve Excel" if duzeltme else "EK-1 PDF ve EK-1 Excel"
        return {
            "baslik": "EK-1 dosyalarını yükle",
            "aciklama": f"{yer} dosyalarını “Belge yükle” bölümünden yükle.",
            "eylem": _baglanti(
                "Belge yükleme bölümüne git", "#belge-yukle",
                f"{yer} dosyalarını yükle; sonra başvurunu gönder." if duzeltme else "",
            ),
            "hayalet": "EK-1",
        }
    form_adresi = reverse("ek1_formu", args=[basvuru.pk])
    uretilen = belgeler.get(Belge.Tur.EK1_URETILEN)
    imzali = belgeler.get(Belge.Tur.EK1_IMZALI)
    if uretim and uretim.durum in (DenetimIsi.Durum.BEKLIYOR, DenetimIsi.Durum.CALISIYOR):
        return {
            "baslik": "EK-1'in hazırlanıyor",
            "aciklama": "EK-1 hazırlanıyor. Hazır olunca bu sayfa kendiliğinden yenilenir.",
            "yenile": True,
        }
    if uretim and uretim.durum == DenetimIsi.Durum.HATA and not uretilen:
        return {
            "baslik": "EK-1 oluşturulamadı",
            "aciklama": "EK-1 oluşturulamadı. Formu açıp yeniden oluşturmayı dene.",
            "eylem": _baglanti("EK-1 formunu aç", form_adresi),
        }
    if not hasattr(basvuru, "ek1_formu"):
        return {
            "baslik": "Önce EK-1 formunu doldur",
            "aciklama": "Staj yerini, tarihleri ve işyeri yetkilisini yazarsın. Sistem formu "
            "kurallara göre kontrol eder, sonra yazdırılacak EK-1'i hazırlar.",
            "eylem": _baglanti("EK-1 formunu doldur", form_adresi),
            "hayalet": "EK-1",
        }
    if not uretilen:
        return {
            "baslik": "EK-1 formunu düzelt" if duzeltme else "EK-1 formunu tamamla",
            "aciklama": "Formu kontrol et; hata yoksa “EK-1'i oluştur” düğmesiyle yazdırılacak "
            "EK-1'i hazırla.",
            "eylem": _baglanti(
                "EK-1 formunu düzelt" if duzeltme else "EK-1 formuna devam et", form_adresi
            ),
            "hayalet": "EK-1",
        }
    if imzali and (not duzeltme or (duzeltme_ani and imzali.yukleme_zamani > duzeltme_ani)):
        return {
            "baslik": "Başvurunu yeniden gönder" if duzeltme else "Başvurunu gönder",
            "aciklama": "İmzalı EK-1'in yüklendi. Aydınlatma metnini okuduğunu işaretleyip "
            "başvurunu komisyona gönder.",
            "eylem": _gonder("Yeniden gönder" if duzeltme else "Başvuruyu gönder"),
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
        eylem["ikinci"].append(_baglanti("Formdaki bilgileri düzelt", form_adresi))
        # Masada düzeltmede açıklamanın yerini not alır; adımlar ipucunda kalır.
        eylem["ipucu"] += (
            ". Formu değiştirirsen EK-1 yeniden hazırlanır: yeni EK-1'i indir, yazdır, "
            "imzalat, tara ve yükle."
        )
    return {
        "baslik": "EK-1'ini imzalat ve yükle",
        "aciklama": "EK-1'i indirip yazdır. Onay tarihini yazıp imzala, işyerine imzalatıp "
        "kaşelet. İmzalı nüshayı tarayıp PDF olarak yükle.",
        "docx": docx,
        "eylem": eylem,
        "hayalet": "İmzalı EK-1",
    }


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


def _sayilar(basvuru: Basvuru) -> list[dict[str, object]]:
    """Büyük rakamlar: kayıtlı başlangıç tarihi, ona (stajdaysa bitişe) kalan gün, iş günü."""
    bas, bit = basvuru.baslangic_tarihi, basvuru.bitis_tarihi
    if not bas:
        return []
    bugun = timezone.localdate()
    sayilar: list[dict[str, object]] = [
        {"deger": formats.date_format(bas, "j M"), "etiket": "Başlangıç"}
    ]
    if bugun < bas:
        sayilar.append({"deger": (bas - bugun).days, "etiket": "Gün kaldı"})
    elif bit and bugun <= bit:
        sayilar.append({"deger": (bit - bugun).days, "etiket": "Bitişe gün"})
    gun = is_gunu(basvuru)
    if gun != "—":
        sayilar.append({"deger": gun, "etiket": "Staj günü" if basvuru.donem_staji else "İş günü"})
    return sayilar


def ogrenci_masasi(basvuru: Basvuru, hoca_kontrolu: object = None) -> dict[str, object]:
    """Öğrenci ekranının üst bölümü: adım, durum cümlesi, başlık, açıklama, eylem ve 3B sahne."""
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
        "durum": _DURUM_CUMLESI.get(durum, basvuru.get_durum_display()),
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
            if notu:
                masa["not_kim"] = f"Komisyonun notu · {_gun(hoca_kontrolu.olusturma)}"
                masa["not_metni"] = notu
            else:
                masa["aciklama"] = (
                    "Düzeltilecek yerler sana gelen e-postada ve aşağıdaki sonuçlarda."
                )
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
            masa["aciklama"] = (
                "Ön kontrol tamamlanamadı. Komisyon denetim işini yeniden başlatabilir."
            )
        else:
            masa["aciklama"] = (
                "Ön kontrol sürüyor. Sonuç bu sayfada görünecek; sayfa kendiliğinden yenilenir."
            )
            masa["yenile"] = True
    elif durum == D.INCELEMEDE:
        masa["aciklama"] = (
            "Komisyon EK-1'ini inceliyor. Onaylarsa ya da düzeltme isterse sana e-posta "
            "gönderilir ve bu sayfada görünür."
        )
    elif durum == D.ONAYLANDI:
        masa["aciklama"] = (
            "Komisyon başvurunu staj bürosuna gönderecek; gönderince sana e-posta gelir. "
            "Sonra işyerinden aldığın kabul belgesini buraya yüklersin."
        )
    elif durum == D.BUROYA_GONDERILDI:
        masa["baslik"] = "Sırada kabul belgen var"
        masa["aciklama"] = "İşyerinden aldığın imzalı kabul belgesini PDF olarak yükle."
        masa["eylem"] = _yukle(
            basvuru, Belge.Tur.KABUL_BELGESI, "Kabul belgesini yükle", "Kabul belgen alındı."
        )
        masa["hayalet"] = "Kabul belgesi"
    elif durum == D.KABUL_BELGESI_YUKLENDI:
        bas = _gun(basvuru.baslangic_tarihi)
        masa["aciklama"] = (
            f"Staj başlangıç tarihin {bas}. O gün işyerinde ol; dosyan kendiliğinden "
            "“Stajda” olur."
            if bas
            else "Staj başlangıç tarihinde dosyan kendiliğinden “Stajda” olur."
        )
    elif durum == D.STAJDA:
        bitis = basvuru.bitis_tarihi
        bitti = bitis is not None and bitis < timezone.localdate()
        masa["baslik"] = "Sırada staj defterin var" if bitti else "Stajın sürüyor"
        masa["aciklama"] = "Staj bitince staj defterini PDF olarak buraya yükle." + (
            f" Staj bitiş tarihin {_gun(bitis)}." if bitis else ""
        )
        masa["eylem"] = _yukle(
            basvuru, Belge.Tur.DEFTER, "Defteri yükle", "Staj defterin alındı."
        )
        masa["hayalet"] = "Staj defteri"
    elif durum == D.DEFTER_YUKLENDI:
        masa["aciklama"] = (
            "Komisyon staj defterini okuyor. Düzeltme isterse sana e-posta gelir; "
            "sonuç bu sayfada görünür."
        )
    elif durum == D.DEFTER_DUZELTME:
        masa["baslik"] = "Komisyon defterinde düzeltme istedi"
        masa["aciklama"] = (
            "Notlardaki sayfaları düzelt, defterin tamamını yeniden PDF olarak yükle."
        )
        masa["eylem"] = _yukle(
            basvuru, Belge.Tur.DEFTER, "Düzeltilmiş defteri yükle",
            "Düzeltilmiş defterin alındı.",
        )
        defter = belgeler.get(Belge.Tur.DEFTER)
        masa["defter_notlari"] = defter.sayfa_notlari.all() if defter else ()
    elif durum == D.SICIL_YUKLENDI:
        masa["aciklama"] = (
            "Staj defterin onaylandı. İşyerinin doldurduğu sicil fişi bölüme kâğıt olarak "
            "ulaşınca komisyon stajını tamamlar."
        )
    elif durum in (D.TAMAMLANDI, D.AKTARILDI):
        masa["baslik"] = "Stajın tamamlandı"
        masa["aciklama"] = "Tüm adımlar bitti. Belgelerin aşağıda duruyor."

    if masa["baslik"] == _BEKLE:
        masa["baslik"] = _SIRA.get(durum, _BEKLE)
    masa["vurgu"] = _VURGU.get(masa["baslik"], masa["baslik"].split()[-1])
    masa["sayilar"] = _sayilar(basvuru)
    eylem = masa["eylem"]
    yukleme = eylem["belge_turu"] if eylem and eylem["tur"] == "yukle" else None
    biten = ilerleme["biten"]
    masa.update(
        {
            "adim": min(biten + 1, ilerleme["toplam"]),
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
