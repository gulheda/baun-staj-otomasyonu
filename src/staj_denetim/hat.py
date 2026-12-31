"""EK-1 okumalarını ve mevcut madde işlevlerini bir araya getirir."""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from time import perf_counter
from typing import Any

import httpx
from pdfplumber.utils.exceptions import PdfminerException
from pypdfium2 import PdfiumError

from staj_denetim.alanlar import BaslikKutusu, Ek1Alanlari
from staj_denetim.cikarici import alanlari_cikar
from staj_denetim.dogrulayicilar import dahili_mi, tc_kimlik_hatasi, telefon_turu, telefonlari_ayir
from staj_denetim.imza_kase import ImzaKaseOkumasi, KutuOkumasi, imza_kase_degerlendir
from staj_denetim.kurallar import firma, model_maddeleri, ogrenci, secimler, tarihler, yetkili
from staj_denetim.kurallar.imza_kase_maddeleri import madde_19, madde_20, madde_22
from staj_denetim.kurallar.kase import ilk_gecerli_telefon
from staj_denetim.kurallar.temel import sonuc
from staj_denetim.model_istemcisi import ModelIstemcisi
from staj_denetim.pdf_yapisi import PdfIncelemesi, kutudaki_yapistirma, pdf_incele, sayfa_goruntusu
from staj_denetim.sonuc import BelgeDenetimSonucu, DenetimIzi, Karar, KuralSonucu
from staj_denetim.tekrar import GoruntuKonumu, tekrar_gruplari

# İşlevler ve sıralı argümanları. Tarihlerden ikisi belge dışından sağlanır.
_ALAN_MADDELERI: dict[int, tuple[Callable[..., KuralSonucu], tuple[str, ...]]] = {
    0: (model_maddeleri.madde_0, ("sag_ust_ibare", "baslik_metni")),
    1: (ogrenci.madde_1, ("ogrenci_no", "bugun")),
    2: (ogrenci.madde_2, ("ad_soyad",)),
    3: (ogrenci.madde_3, ("tc_kimlik", "uyruk")),
    4: (ogrenci.madde_4, ("eposta", "telefon")),
    5: (firma.madde_5, ("firma_adi",)),
    6: (firma.madde_6, ("faaliyet_alani",)),
    7: (firma.madde_7, ("firma_telefonu", "firma_kasesi", "yurt_disi")),
    8: (firma.madde_8, ("firma_epostasi", "firma_kasesi")),
    9: (model_maddeleri.madde_9, ("calisan_sayisi", "calisan_sayisi_deger")),
    10: (
        model_maddeleri.madde_10,
        ("muhendis_sayisi_alani", "muhendis_sayisi_deger", "muhendis_alanlari"),
    ),
    11: (secimler.madde_11, ("yurt_disi",)),
    12: (tarihler.madde_12, ("baslangic", "bitis")),
    13: (secimler.madde_13, ("cumartesi",)),
    14: (secimler.madde_14, ("ucret",)),
    15: (yetkili.madde_15, ("yetkili_ad_soyad",)),
    16: (yetkili.madde_16, ("yetkili_unvan",)),
    17: (yetkili.madde_17, ("yetkili_eposta", "yetkili_kasesi")),
    18: (
        yetkili.madde_18,
        ("yetkili_telefon", "yetkili_kasesi", "firma_telefonu", "firma_kasesi", "yurt_disi"),
    ),
    21: (tarihler.madde_21, ("onay_tarihi", "yukleme_tarihi", "baslangic")),
    25: (model_maddeleri.madde_25, ("baslik_kutusu",)),
    26: (tarihler.madde_26, ("baslangic", "bitis", "gun_sayisi_alani", "cumartesi")),
}
_GORSSEL_ALANLAR = {19: "yetkili_kase", 20: "yetkili_imza", 22: "ogrenci_imza"}
_MODEL_MADDELERI = {0, 9, 10, 25, *_GORSSEL_ALANLAR}
_MADDELER = sorted(_ALAN_MADDELERI.keys() | _GORSSEL_ALANLAR.keys())


@dataclass(frozen=True)
class BelgeGirdisi:
    pdf: bytes
    belge_kimligi: str
    yukleme_tarihi: date
    donem_staji: bool = False
    # Dönem stajında başvurudaki staj günleri (0=Pazartesi); belgeden okunmaz.
    staj_gunleri: tuple[int, ...] | None = None
    # K-34: dönem stajında süre bu güne göre; None ise yükleme tarihi.
    ilk_gonderim: date | None = None


def _firma_telefonu_gerekli(alan: Ek1Alanlari) -> bool:
    # Madde 18, yalnızca dahili numaralar için firma numarasını arar.
    numaralar = telefonlari_ayir(alan.yetkili_telefon)
    bicime_uymayanlar = [n for n in numaralar if telefon_turu(n) == "gecersiz"]
    return (
        bool(bicime_uymayanlar)
        and all(dahili_mi(n) for n in bicime_uymayanlar)
        and not (alan.firma_kasesi.var and ilk_gecerli_telefon(alan.firma_kasesi.telefonlar))
    )


def alan_maddesi(
    madde: int,
    alan: Ek1Alanlari,
    yukleme_tarihi: date | None,
    bugun: date,
    donem_staji: bool = False,
    staj_gunleri: tuple[int, ...] | None = None,
    ilk_gonderim: date | None = None,
    pencere_serbest: bool = False,
) -> KuralSonucu:
    """Okunan veya formdan gelen alanlara aynı madde işlevini uygular."""
    islev, adlar = _ALAN_MADDELERI[madde]
    dis_degerler = {"yukleme_tarihi": yukleme_tarihi, "bugun": bugun}
    degerler = {ad: getattr(alan, ad, dis_degerler.get(ad)) for ad in adlar}
    okunamayan = [ad for ad, deger in degerler.items() if deger is None]
    if madde in (9, 10):
        # Sayı yorumu null olabilir. Okuma durumu formdaki ham metinden anlaşılır.
        okunamayan = [ad for ad in okunamayan if not ad.endswith("_deger")]
    if madde == 3 and "uyruk" in okunamayan:
        tc = alan.tc_kimlik or ""
        if not tc.lstrip().startswith("99") or tc_kimlik_hatasi(tc) is not None:
            okunamayan.remove("uyruk")
    if madde in (7, 18) and "yurt_disi" in okunamayan:
        okunamayan.remove("yurt_disi")  # okunamayan seçim Türkiye numarası beklenir demektir
    if madde == 18 and "firma_telefonu" in okunamayan and not _firma_telefonu_gerekli(alan):
        okunamayan.remove("firma_telefonu")
    if madde == 25:
        okunamayan.extend(
            f"baslik_kutusu.{ad}"
            for ad in BaslikKutusu.model_fields
            if getattr(alan.baslik_kutusu, ad) is None
        )
    if okunamayan:
        gerekce = ". ".join(f"{ad} okunamadı" for ad in okunamayan)
        return sonuc(madde, Karar.BELIRSIZ, f"{gerekce}.", dict.fromkeys(okunamayan))
    if madde == 26:
        # Staj türü ve günleri belgeden değil başvurudan gelir.
        return islev(
            *degerler.values(),
            donem_staji=donem_staji,
            staj_gunleri=staj_gunleri,
            pencere_serbest=pencere_serbest,
        )
    if madde == 21:
        return islev(*degerler.values(), donem_staji=donem_staji, ilk_gonderim=ilk_gonderim)
    if madde in (0, 25):
        # Dönem stajında EK-1A başlığı ve başlık kutusu beklenir.
        return islev(*degerler.values(), donem_staji=donem_staji)
    return islev(*degerler.values())


def imza_kase_maddeleri(
    okuma: ImzaKaseOkumasi, inceleme: PdfIncelemesi, tekrarlar: list[GoruntuKonumu]
) -> dict[int, KuralSonucu]:
    tekrar_indisleri = {(uye.sayfa, uye.goruntu) for uye in tekrarlar}
    tekrar_incelemesi = PdfIncelemesi(
        [
            replace(
                sayfa,
                gomulu_goruntuler=[
                    goruntu
                    for j, goruntu in enumerate(sayfa.gomulu_goruntuler)
                    if (i, j) in tekrar_indisleri
                ],
            )
            for i, sayfa in enumerate(inceleme.sayfalar)
        ]
    )
    yetkili_pdf = kutudaki_yapistirma(inceleme, "yetkili")
    yetkili_tekrar = kutudaki_yapistirma(tekrar_incelemesi, "yetkili") is True

    def yetkili_pdf_kaniti(oge: KutuOkumasi) -> bool | None:
        if yetkili_pdf is True and oge.yapistirilmis_gorunum is False:
            return False
        return yetkili_pdf

    kase, imza = okuma.yetkili_kase, okuma.yetkili_imza
    # İki öğede de görsel iz yoksa ortak kutudaki tekrar kaşeye atanır.
    kase_tekrari = yetkili_tekrar and (
        kase.yapistirilmis_gorunum is not False or imza.yapistirilmis_gorunum is False
    )
    imza_tekrari = (
        yetkili_tekrar
        and imza.yapistirilmis_gorunum is True
        and kase.yapistirilmis_gorunum is False
    )
    return {
        19: madde_19(kase, yetkili_pdf_kaniti(kase), kase_tekrari),
        20: madde_20(imza, yetkili_pdf_kaniti(imza), imza_tekrari),
        22: madde_22(
            okuma.ogrenci_imza,
            kutudaki_yapistirma(inceleme, "ogrenci"),
            kutudaki_yapistirma(tekrar_incelemesi, "ogrenci") is True,
        ),
    }


class _ModelAdimiHatasi(Exception):
    pass


def _model_adimi[T](
    ad: str,
    istemci: ModelIstemcisi,
    iz: DenetimIzi,
    islev: Callable[[ModelIstemcisi], T],
) -> tuple[T | None, str | None]:
    class TekCagri:
        def tamamla(
            self,
            istem: str,
            goruntuler: list[bytes] | None = None,
            json_semasi: dict[str, Any] | None = None,
        ) -> str:
            if ad in iz.ham_yanitlar:
                raise _ModelAdimiHatasi("Model yanıtı JSON şemasına uymadı.")
            try:
                yanit = istemci.tamamla(istem, goruntuler=goruntuler, json_semasi=json_semasi)
            except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as hata:
                raise _ModelAdimiHatasi(str(hata) or type(hata).__name__) from hata
            iz.ham_yanitlar[ad] = yanit
            return yanit

    try:
        return islev(TekCagri()), None
    except _ModelAdimiHatasi as hata:
        return None, str(hata)


def _alan_cikarimi_basarisiz(hata: str) -> list[KuralSonucu]:
    return [
        model_maddeleri.madde_0(None, None)
        if madde == 0
        else sonuc(madde, Karar.BELIRSIZ, f"alan çıkarımı başarısız: {hata}", {"hata": hata})
        for madde in _MADDELER
    ]


def _madde_sonuclari(
    belge_turu: KuralSonucu,
    alan: Ek1Alanlari,
    yukleme_tarihi: date,
    bugun: date,
    diger: dict[int, KuralSonucu],
    donem_staji: bool = False,
    staj_gunleri: tuple[int, ...] | None = None,
    ilk_gonderim: date | None = None,
) -> list[KuralSonucu]:
    if belge_turu.karar is Karar.KAPSAM_DISI:
        return [
            belge_turu
            if madde == 0
            else sonuc(madde, Karar.KAPSAM_DISI, "Belge EK-1 yaz stajı formu değil", {})
            for madde in _MADDELER
        ]
    saglanan = diger | {0: belge_turu}
    return [
        saglanan[madde]
        if madde in saglanan
        else alan_maddesi(
            madde, alan, yukleme_tarihi, bugun, donem_staji, staj_gunleri, ilk_gonderim
        )
        for madde in _MADDELER
    ]


type _PdfHazirligi = PdfIncelemesi | str
_PDF_HATALARI = (PdfminerException, PdfiumError, IndexError, ValueError)


def _denetle(
    belge: BelgeGirdisi,
    istemci: ModelIstemcisi,
    bugun: date,
    hazirlik: _PdfHazirligi,
    tekrarlar: list[GoruntuKonumu],
    inceleme_suresi: float,
) -> BelgeDenetimSonucu:
    baslama = perf_counter()
    iz = DenetimIzi(model_adi=getattr(istemci, "model_adi", type(istemci).__name__))

    def bitir(sonuclar: list[KuralSonucu]) -> BelgeDenetimSonucu:
        iz.sure_saniye = inceleme_suresi + (perf_counter() - baslama)
        return BelgeDenetimSonucu(belge_kimligi=belge.belge_kimligi, sonuclar=sonuclar, iz=iz)

    if isinstance(hazirlik, str):
        iz.hata = hazirlik
        return bitir(_alan_cikarimi_basarisiz(hazirlik))
    try:
        sayfa = sayfa_goruntusu(belge.pdf, sayfa=0)
    except _PDF_HATALARI as hata:
        iz.hata = f"PDF sayfası görüntülenemedi ({hata})."
        return bitir(_alan_cikarimi_basarisiz(iz.hata))

    cikarim, alan_hatasi = _model_adimi(
        "alanlar", istemci, iz, lambda tek: alanlari_cikar(tek, [sayfa])
    )
    okuma, imza_hatasi = _model_adimi(
        "imza_kase", istemci, iz, lambda tek: imza_kase_degerlendir(tek, sayfa)
    )
    alan_hatasi = cikarim.hata if cikarim else alan_hatasi
    hatalar = [
        f"{ad}: {hata}"
        for ad, hata in (("alanlar", alan_hatasi), ("imza/kaşe", imza_hatasi))
        if hata is not None
    ]
    iz.hata = " ".join(hatalar) or None
    if cikarim is None or cikarim.alanlar is None:
        return bitir(_alan_cikarimi_basarisiz(alan_hatasi or "Alanlar alınamadı."))

    alan = cikarim.alanlar
    belge_turu = alan_maddesi(0, alan, belge.yukleme_tarihi, bugun, belge.donem_staji)
    diger = {}
    if belge_turu.karar is not Karar.KAPSAM_DISI:
        if okuma is None:
            belirsiz = KutuOkumasi(
                var=None,
                islak=None,
                yapistirilmis_gorunum=None,
                gerekce=f"İmza/kaşe model yanıtı alınamadı ({imza_hatasi}).",
            )
            okuma = ImzaKaseOkumasi(
                yetkili_kase=belirsiz, yetkili_imza=belirsiz, ogrenci_imza=belirsiz
            )
        diger = imza_kase_maddeleri(okuma, hazirlik, tekrarlar)
    return bitir(
        _madde_sonuclari(
            belge_turu,
            alan,
            belge.yukleme_tarihi,
            bugun,
            diger,
            belge.donem_staji,
            belge.staj_gunleri,
            belge.ilk_gonderim,
        )
    )


def belge_denetle(
    pdf: bytes,
    belge_kimligi: str,
    yukleme_tarihi: date,
    istemci: ModelIstemcisi,
    bugun: date,
    donem_staji: bool = False,
    staj_gunleri: tuple[int, ...] | None = None,
    ilk_gonderim: date | None = None,
) -> BelgeDenetimSonucu:
    girdi = BelgeGirdisi(
        pdf, belge_kimligi, yukleme_tarihi, donem_staji, staj_gunleri, ilk_gonderim
    )
    return toplu_denetle([girdi], istemci, bugun)[0]


def toplu_denetle(
    belgeler: list[BelgeGirdisi], istemci: ModelIstemcisi, bugun: date
) -> list[BelgeDenetimSonucu]:
    hazirliklar: dict[str, _PdfHazirligi] = {}
    inceleme_sureleri: dict[str, float] = {}
    for belge in belgeler:
        kimlik = belge.belge_kimligi
        if kimlik in hazirliklar:
            raise ValueError(f"Belge kimliği birden fazla kez kullanılmış ({kimlik}).")
        baslama = perf_counter()
        try:
            hazirliklar[kimlik] = pdf_incele(belge.pdf)
        except _PDF_HATALARI as hata:
            hazirliklar[kimlik] = f"PDF incelenemedi ({hata})."
        inceleme_sureleri[kimlik] = perf_counter() - baslama

    incelemeler = {k: v for k, v in hazirliklar.items() if isinstance(v, PdfIncelemesi)}
    tekrarlar: dict[str, list[GoruntuKonumu]] = defaultdict(list)
    for grup in tekrar_gruplari(incelemeler):
        for uye in grup.uyeler:
            tekrarlar[uye.belge_kimligi].append(uye)
    return [
        _denetle(
            belge,
            istemci,
            bugun,
            hazirliklar[belge.belge_kimligi],
            tekrarlar[belge.belge_kimligi],
            inceleme_sureleri[belge.belge_kimligi],
        )
        for belge in belgeler
    ]


def etiketten_denetle(
    belge_kimligi: str,
    yukleme_tarihi: date,
    alan: Ek1Alanlari,
    okuma: ImzaKaseOkumasi,
    beklenen: dict[int, Karar],
    bugun: date,
    donem_staji: bool = False,
    staj_gunleri: tuple[int, ...] | None = None,
) -> BelgeDenetimSonucu:
    baslama = perf_counter()
    eksik = _MODEL_MADDELERI - beklenen.keys()
    if eksik:
        raise ValueError(f"{belge_kimligi} etiketinde madde kararı eksik ({sorted(eksik)}).")
    etiket_sonuclari = {}
    for madde in _MODEL_MADDELERI:
        kanit: dict[str, Any] = {"kaynak": "etiket"}
        if madde in _GORSSEL_ALANLAR:
            kanit["okuma"] = getattr(okuma, _GORSSEL_ALANLAR[madde]).model_dump()
        etiket_sonuclari[madde] = sonuc(madde, beklenen[madde], "Karar etiketten alındı.", kanit)
    sonuclar = _madde_sonuclari(
        etiket_sonuclari[0],
        alan,
        yukleme_tarihi,
        bugun,
        etiket_sonuclari,
        donem_staji,
        staj_gunleri,
    )
    return BelgeDenetimSonucu(
        belge_kimligi=belge_kimligi,
        sonuclar=sonuclar,
        iz=DenetimIzi(sure_saniye=perf_counter() - baslama),
    )
