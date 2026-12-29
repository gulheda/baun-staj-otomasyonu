"""EK-1 şablonunu doldurur ve bağımsız kural etiketlerini üretir."""

import json
import re
from collections.abc import Sequence
from copy import deepcopy
from datetime import date, timedelta
from io import BytesIO
from itertools import cycle, islice
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from docx import Document
from docx.document import Document as DocxBelgesi
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from docx.text.paragraph import Paragraph
from PIL import Image

from staj_denetim.alanlar import BaslikKutusu, Ek1Alanlari
from staj_denetim.imza_kase import ImzaKaseOkumasi, KutuOkumasi
from staj_denetim.kurallar import firma, ogrenci, secimler, tarihler, yetkili
from staj_denetim.kurallar.kase import KaseOkumasi
from staj_denetim.kurallar.model_maddeleri import EK1A_BASLIK_KUTUSU
from staj_denetim.kurallar.tarihler import GUN_ADLARI
from staj_denetim.sentetik.gorseller import YAPISTIRMA_BOYUTLARI, imza_goruntusu, kase_goruntusu
from staj_denetim.sentetik.varyantlar import Varyant, donem_varyantlari, varyantlar
from staj_denetim.sonuc import Karar

_KOK = Path(__file__).resolve().parents[3]
_SABLON = _KOK / "sablonlar" / "KDYS.FR.0296.docx"
_ADLAR = ("Ayşe Yılmaz", "Deniz Örnek", "Ekin Deneme", "Ada Örnek")
_FIRMALAR = ("Örnek Yazılım", "Deneme Veri", "Kurgu Teknoloji")
_UNVAN = "Proje Sorumlusu"

# Şablondaki tablo, satır ve sütun indisleri. Birleşik alanlar aşağıda doldurulur.
_HUCRELER = {
    "ad_soyad": (0, 1, 1),
    "ogrenci_no": (0, 3, 1),
    "firma_adi": (1, 0, 1),
    "faaliyet_alani": (1, 1, 1),
    "firma_telefonu": (1, 2, 1),
    "firma_epostasi": (1, 4, 1),
    "calisan_sayisi": (1, 5, 1),
    "muhendis_sayisi_alani": (1, 6, 1),
    "yurt_disi": (1, 0, 3),
    "baslangic": (1, 1, 3),
    "bitis": (1, 2, 3),
    "gun_sayisi_alani": (1, 3, 3),
    "cumartesi": (1, 5, 3),
    "ucret": (1, 6, 3),
    "yetkili_ad_soyad": (2, 0, 1),
    "yetkili_unvan": (2, 1, 1),
    "yetkili_eposta": (2, 2, 1),
    "yetkili_telefon": (2, 3, 1),
}
_BASLIK_ALANLARI = ("dokuman_no", "ilk_yayin_tarihi", "revizyon_tarihi", "revizyon_no", "sayfa_no")


def _kimlik_numarasi(rastgele: Random, *, yabanci: bool, onuncu_hane_bozuk: bool) -> str:
    haneler = [9, 9] if yabanci else [rastgele.randint(1, 8)]
    haneler.extend(rastgele.randrange(10) for _ in range(9 - len(haneler)))
    onuncu = (7 * sum(haneler[::2]) - sum(haneler[1::2])) % 10
    haneler.append((onuncu + onuncu_hane_bozuk) % 10)
    haneler.append(sum(haneler) % 10)
    return "".join(map(str, haneler))


def _alanlari_uret(varyant: Varyant, rastgele: Random) -> tuple[Ek1Alanlari, date]:
    ad, yetkili_adi = rastgele.sample(_ADLAR, 2)
    firma_adi = rastgele.choice(_FIRMALAR)
    firma_tel = f"0216 555 {rastgele.randrange(100):02d} {rastgele.randrange(100):02d}"
    if varyant.bozuk_madde == 19:
        firma_adi = _FIRMALAR[0]
        firma_tel = "0216 555 00 00"

    baslangic, bitis = varyant.tarihler
    yukleme = baslangic - timedelta(days=varyant.yukleme_kalan_gun)
    onay = baslangic - timedelta(days=25)
    firma_kasesi = KaseOkumasi.yok()
    if varyant.firma_kasesi == "telefonlu":
        firma_kasesi = KaseOkumasi(
            var=True, metin=f"{firma_adi}\n{firma_tel}", telefonlar=[firma_tel]
        )

    if varyant.bozuk_madde == 19:
        yetkili_kasesi = KaseOkumasi(
            var=True, metin=f"{firma_adi}\n{firma_tel}", telefonlar=[firma_tel]
        )
    else:
        satirlar = [yetkili_adi, _UNVAN]
        if varyant.bozuk_madde != 7 or varyant.alanlar.get("firma_telefonu") != "":
            satirlar.insert(0, firma_adi)
        yetkili_kasesi = KaseOkumasi(var=True, metin="\n".join(satirlar))

    revizyon_bozuk = varyant.bozuk_madde == 25
    alanlar = Ek1Alanlari(
        sag_ust_ibare="EK-1",
        baslik_metni="ZORUNLU STAJ KABUL  FORMU (Yaz stajı)",
        ogrenci_no=f"202313709{rastgele.randrange(1000):03d}",
        ad_soyad=ad,
        tc_kimlik=_kimlik_numarasi(
            rastgele,
            yabanci=varyant.yabanci_kimlik,
            onuncu_hane_bozuk=varyant.kimlik_hanesi_bozuk,
        ),
        uyruk="" if varyant.yabanci_kimlik else "T.C.",
        eposta="ogrenci@example.test",
        telefon=(
            firma_tel
            if varyant.ogrenci_sabit_hat
            else f"0532 123 {rastgele.randrange(100):02d} {rastgele.randrange(100):02d}"
        ),
        firma_adi=firma_adi,
        faaliyet_alani="Yazılım geliştirme",
        firma_telefonu=firma_tel,
        firma_epostasi="firma@example.test",
        calisan_sayisi="35",
        muhendis_sayisi_alani="2 Bilgisayar Mühendisi",
        firma_kasesi=firma_kasesi,
        yurt_disi="H",
        baslangic=baslangic.strftime("%d.%m.%Y"),
        bitis=bitis.strftime("%d.%m.%Y"),
        cumartesi="H",
        ucret="H",
        gun_sayisi_alani="20 gün",
        yetkili_ad_soyad=yetkili_adi,
        yetkili_unvan=_UNVAN,
        yetkili_eposta="yetkili@example.test",
        yetkili_telefon=f"0532 123 {rastgele.randrange(100):02d} {rastgele.randrange(100):02d}",
        yetkili_kasesi=yetkili_kasesi,
        onay_tarihi=onay.strftime("%d.%m.%Y"),
        baslik_kutusu=BaslikKutusu(
            dokuman_no="KDYS.FR.0296",
            ilk_yayin_tarihi="19.03.2025",
            revizyon_tarihi="14/07/2026" if revizyon_bozuk else "08.07.2026",
            revizyon_no="00" if revizyon_bozuk else "01",
            sayfa_no="1/1",
        ),
        calisan_sayisi_deger=35,
        muhendis_sayisi_deger=2,
        muhendis_alanlari=["Bilgisayar Mühendisi"],
    )
    if varyant.staj_gunleri is not None:
        alanlar = alanlar.model_copy(
            update={
                "sag_ust_ibare": "EK-1A",
                "baslik_metni": "ZORUNLU STAJ KABUL FORMU (Dönem İçi)",
                "baslik_kutusu": EK1A_BASLIK_KUTUSU,
            }
        )
    return Ek1Alanlari.model_validate(alanlar.model_dump() | varyant.alanlar), yukleme


def _beklenen(alan: Ek1Alanlari, yukleme: date, varyant: Varyant) -> dict[int, Karar]:
    sonuclar = (
        ogrenci.madde_1(alan.ogrenci_no, varyant.tarihler[0]),
        ogrenci.madde_2(alan.ad_soyad),
        ogrenci.madde_3(alan.tc_kimlik, alan.uyruk),
        ogrenci.madde_4(alan.eposta, alan.telefon),
        firma.madde_5(alan.firma_adi),
        firma.madde_6(alan.faaliyet_alani),
        firma.madde_7(alan.firma_telefonu, alan.firma_kasesi),
        firma.madde_8(alan.firma_epostasi, alan.firma_kasesi),
        secimler.madde_11(alan.yurt_disi),
        tarihler.madde_12(alan.baslangic or "", alan.bitis or ""),
        secimler.madde_13(alan.cumartesi),
        secimler.madde_14(alan.ucret),
        yetkili.madde_15(alan.yetkili_ad_soyad),
        yetkili.madde_16(alan.yetkili_unvan),
        yetkili.madde_17(alan.yetkili_eposta, alan.yetkili_kasesi),
        yetkili.madde_18(
            alan.yetkili_telefon, alan.yetkili_kasesi, alan.firma_telefonu, alan.firma_kasesi
        ),
        tarihler.madde_21(alan.onay_tarihi or "", yukleme, alan.baslangic or ""),
        tarihler.madde_26(
            alan.baslangic or "",
            alan.bitis or "",
            alan.gun_sayisi_alani or "",
            alan.cumartesi or "",
            donem_staji=varyant.donem_staji,
            staj_gunleri=varyant.staj_gunleri,
        ),
    )
    kararlar = {s.madde: s.karar for s in sonuclar} | varyant.model_kararlari()
    return dict(sorted(kararlar.items()))


def _yaz(paragraf: Paragraph, metin: str, *, el_yazisi: bool = False) -> None:
    calisma = paragraf.runs[0] if paragraf.runs else paragraf.add_run()
    for diger in paragraf.runs[1:]:
        diger.clear()
    calisma.text = metin
    calisma.font.size = Pt(10)
    if el_yazisi:
        calisma.font.name = "Bradley Hand"


def _bindir(
    paragraf: Paragraph,
    resim: Image.Image,
    *,
    ad: str,
    konum: tuple[int, int],
    boyut: tuple[int, int],
) -> None:
    """Görseli metin akışını etkilemeden hücredeki ilk satıra sabitler."""
    png = BytesIO()
    resim.save(png, format="PNG")
    png.seek(0)
    ilk = paragraf.runs[0] if paragraf.runs else None
    run = paragraf.add_run()
    if ilk is not None:
        ilk._element.addprevious(run._element)
    satir_ici = run.add_picture(png, width=Pt(boyut[0]), height=Pt(boyut[1]))._inline
    anchor = OxmlElement("wp:anchor")
    for nitelik, deger in {
        "simplePos": "0",
        "relativeHeight": "1",
        "behindDoc": "0",
        "locked": "0",
        "layoutInCell": "1",
        "allowOverlap": "1",
        "distT": "0",
        "distB": "0",
        "distL": "0",
        "distR": "0",
    }.items():
        anchor.set(nitelik, deger)
    basit_konum = OxmlElement("wp:simplePos")
    basit_konum.set("x", "0")
    basit_konum.set("y", "0")
    anchor.append(basit_konum)
    for yon, gore, deger in zip("HV", ("character", "line"), konum, strict=True):
        konum_nesnesi = OxmlElement(f"wp:position{yon}")
        konum_nesnesi.set("relativeFrom", gore)
        ofset = OxmlElement("wp:posOffset")
        ofset.text = str(Pt(deger))
        konum_nesnesi.append(ofset)
        anchor.append(konum_nesnesi)
    anchor.append(satir_ici.extent)
    anchor.append(OxmlElement("wp:wrapNone"))
    satir_ici.docPr.set("descr", ad)
    for oge in list(satir_ici):
        anchor.append(oge)
    satir_ici.getparent().replace(satir_ici, anchor)


def _ek1a_bolumu(belge: DocxBelgesi, alan: Ek1Alanlari, staj_gunleri: Sequence[int]) -> None:
    """EK-1 şablonunu fakültenin EK-1A düzenine çevirir: ibare, başlık ve staj günleri bölümü."""
    # shortcut: EK-1A, KDYS.FR.0296 şablonundan türetilir (fakülte formu depoda tutulmuyor);
    # fakülte EK-1A şablonu depoya alınırsa doğrudan o doldurulmalı.
    # K-33: başlık kutusu numarası KDYS.FR.0398.
    belge.paragraphs[0].runs[-1].text = alan.sag_ust_ibare or ""
    parantez = re.search(r"\(([^)]*)\)", alan.baslik_metni or "")
    for metin in belge.sections[0].header._element.iter(qn("w:t")):
        if metin.text == "Yaz stajı" and parantez:
            metin.text = parantez.group(1)
    yetkili = belge.tables[2]._tbl
    baslik = deepcopy(belge.element.body[list(belge.element.body).index(yetkili) - 1])
    for fazla in baslik.findall(qn("w:r"))[1:]:
        baslik.remove(fazla)
    baslik.find(qn("w:r")).find(qn("w:t")).text = (
        "DÖNEM İÇİ STAJLARDA STAJ GÜNLERİNİ İŞARETLEYİNİZ (Madde 6-c)"
    )
    tablo = belge.add_table(rows=2, cols=len(GUN_ADLARI))
    tablo.style = "Table Grid"
    for sira, ad in enumerate(GUN_ADLARI):
        _yaz(tablo.cell(0, sira).paragraphs[0], ad)
        isaret = tablo.cell(1, sira).paragraphs[0]
        _yaz(isaret, "X" if sira in staj_gunleri else "")
        isaret.alignment = WD_ALIGN_PARAGRAPH.CENTER
    yetkili.addnext(tablo._tbl)
    yetkili.addnext(baslik)


def ek1_docx_uret(alan: Ek1Alanlari, staj_gunleri: Sequence[int] | None = None) -> bytes:
    """KDYS.FR.0296 şablonunu elle onaylanacak alanları boş bırakarak doldurur.

    staj_gunleri verilirse (dönem stajı) belge EK-1A olarak, işaretli günlerle üretilir.
    """
    belge = Document(_SABLON)
    belge.core_properties.author = ""
    belge.core_properties.last_modified_by = ""
    belge.core_properties.title = "EK-1" if staj_gunleri is None else "EK-1A"
    for ad, (tablo, satir, sutun) in _HUCRELER.items():
        _yaz(belge.tables[tablo].cell(satir, sutun).paragraphs[0], getattr(alan, ad) or "")

    ogrenci_tablosu = belge.tables[0]
    kimlik = alan.tc_kimlik or ""
    uyruk = alan.uyruk or ""
    kimlik_eki = kimlik.partition("/")[2].strip()
    if uyruk and kimlik_eki.casefold() != uyruk.strip().casefold():
        kimlik = " / ".join(deger for deger in (kimlik, uyruk) if deger)
    iletisim = " / ".join(deger for deger in (alan.eposta, alan.telefon) if deger)
    _yaz(ogrenci_tablosu.cell(0, 1).paragraphs[0], kimlik)
    _yaz(ogrenci_tablosu.cell(3, 3).paragraphs[0], iletisim)

    baslik = belge.sections[0].header.tables[0]
    for sira, ad in enumerate(_BASLIK_ALANLARI):
        _yaz(
            baslik.cell(sira, 4).paragraphs[0],
            getattr(alan.baslik_kutusu, ad) or "",
        )
    if staj_gunleri is not None:
        _ek1a_bolumu(belge, alan, staj_gunleri)
    cikti = BytesIO()
    belge.save(cikti)
    return cikti.getvalue()


def _docx_doldur(alan: Ek1Alanlari, varyant: Varyant, rastgele: Random) -> DocxBelgesi:
    belge = Document(BytesIO(ek1_docx_uret(alan, varyant.staj_gunleri)))
    belge.core_properties.title = "Sentetik EK-1"
    # EK-1A'da yetkili ile onay tablosu arasında staj günleri tablosu vardır.
    tablolar = belge.tables
    firma_tablosu, yetkili_tablosu, onay_tablosu = tablolar[1], tablolar[2], tablolar[-1]
    onay = onay_tablosu.cell(1, 0).paragraphs[-1]
    _yaz(onay, f"Tarih: {alan.onay_tarihi}            İmza:")
    if varyant.bozuk_madde == 25:
        revizyon = belge.sections[0].header.tables[0].cell(2, 4).paragraphs[0]
        _yaz(revizyon, alan.baslik_kutusu.revizyon_tarihi or "", el_yazisi=True)

    if alan.firma_kasesi.metin:
        _bindir(
            firma_tablosu.cell(3, 1).paragraphs[0],
            kase_goruntusu(alan.firma_kasesi.metin.splitlines(), rastgele),
            ad="Firma kaşesi",
            konum=(-3, -5),
            boyut=(96, 28),
        )
    imza_kase = yetkili_tablosu.cell(1, 2).paragraphs[0]
    yapistirilmis_kase = varyant.bozuk_madde == 19
    kase = kase_goruntusu(
        (alan.yetkili_kasesi.metin or "").splitlines(),
        Random(0) if yapistirilmis_kase else rastgele,
        zemin="beyaz" if yapistirilmis_kase else None,
    )
    _bindir(
        imza_kase,
        kase,
        ad="Yetkili kaşesi",
        konum=(44, -8),
        boyut=YAPISTIRMA_BOYUTLARI["kase"] if yapistirilmis_kase else (79, 26),
    )
    _bindir(
        imza_kase,
        imza_goruntusu(rastgele),
        ad="Yetkili imzası",
        konum=(104, -7),
        boyut=(66, 23),
    )
    yapistirilmis_imza = varyant.bozuk_madde == 22
    _bindir(
        onay,
        imza_goruntusu(rastgele, zemin="yesil" if yapistirilmis_imza else None),
        ad="Öğrenci imzası",
        konum=(118, -9),
        boyut=YAPISTIRMA_BOYUTLARI["imza"] if yapistirilmis_imza else (68, 23),
    )
    return belge


def _gorsel_okumalari(varyant: Varyant) -> ImzaKaseOkumasi:
    islak = KutuOkumasi(
        var=True, islak=True, yapistirilmis_gorunum=False, gerekce="Islak mürekkep görünümü."
    )
    return ImzaKaseOkumasi(
        yetkili_kase=KutuOkumasi(
            var=True, islak=False, yapistirilmis_gorunum=True, gerekce="Beyaz dikdörtgen zemin."
        )
        if varyant.bozuk_madde == 19
        else islak,
        yetkili_imza=islak,
        ogrenci_imza=KutuOkumasi(
            var=True, islak=False, yapistirilmis_gorunum=True, gerekce="Yeşil dikdörtgen zemin."
        )
        if varyant.bozuk_madde == 22
        else islak,
    )


def _docx_kaydet(belge: DocxBelgesi, yol: Path) -> None:
    paket = BytesIO()
    belge.save(paket)
    # python-docx arşiv girdilerine çalışma anını yazar. Tohumun çıktısını
    # dosya düzeyinde de yeniden üretmek için ZIP zaman damgasını sabitle.
    with ZipFile(paket) as kaynak, ZipFile(yol, "w") as hedef:
        for ad in kaynak.namelist():
            hedef.writestr(ZipInfo(ad), kaynak.read(ad), compress_type=ZIP_DEFLATED)


def uret(adet: int, tohum: int, cikti: Path, *, donem: bool = False) -> list[Path]:
    """Eski çıktıları temizler ve varyantlardan DOCX ile etiket JSON'u üretir.

    Dönüş değeri üretilen DOCX yollarıdır.
    """
    if adet < 0:
        raise ValueError("Belge adedi negatif olamaz.")
    if "gercek" in cikti.parts or "gercek" in cikti.resolve().parts:
        raise ValueError("Sentetik çıktı için gerçek belge klasörü kullanılamaz.")
    cikti.mkdir(parents=True, exist_ok=True)
    # PNG'ler ayrı dosyalar olarak yazılmaz, DOCX'e gömülür.
    for yol in cikti.iterdir():
        if (
            re.fullmatch(r"[0-9]{3}\.(docx|etiket\.json|pdf)", yol.name)
            and not yol.is_symlink()
            and yol.is_file()
        ):
            yol.unlink()
    rastgele = Random(tohum)
    belgeler = []
    kaynak = varyantlar + donem_varyantlari if donem else varyantlar
    for sira, varyant in enumerate(islice(cycle(kaynak), adet), start=1):
        alanlar, yukleme = _alanlari_uret(varyant, rastgele)
        etiket = {
            "varyant": varyant.ad,
            "donem_staji": varyant.donem_staji,
            "beklenen": _beklenen(alanlar, yukleme, varyant),
            "alanlar": alanlar.model_dump(mode="json"),
            "aciklama": varyant.aciklama,
            "yukleme_tarihi": yukleme.isoformat(),
            "imza_kase": _gorsel_okumalari(varyant).model_dump(mode="json"),
        }
        if varyant.staj_gunleri is not None:
            etiket["staj_gunleri"] = list(varyant.staj_gunleri)
        yol = cikti / f"{sira:03d}.docx"
        etiket_yolu = yol.with_suffix(".etiket.json")
        with TemporaryDirectory(dir=cikti) as gecici:
            taslak = Path(gecici)
            _docx_kaydet(_docx_doldur(alanlar, varyant, rastgele), taslak / yol.name)
            (taslak / etiket_yolu.name).write_text(
                json.dumps(etiket, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            (taslak / yol.name).replace(yol)
            (taslak / etiket_yolu.name).replace(etiket_yolu)
        belgeler.append(yol)
    return belgeler


_EK2_SABLON = _KOK / "sablonlar" / "KDYS.FR.0298.docx"
# (tablo, satır) → değer anahtarı; değer hücresi öğrenci tablosunda 1., firma tablosunda 2. sütun.
EK2_HUCRELERI = {
    (0, 1): "ad_soyad",
    (0, 2): "tc_kimlik",
    (0, 3): "dogum_tarihi",
    (0, 4): "ogrenci_no",
    (0, 5): "bolum",
    (0, 6): "iletisim",
    (1, 0): "vergi_no",
    (1, 1): "sgk_sicil_no",
    (1, 2): "vergi_dairesi",
    (1, 3): "firma_adi",
    (1, 4): "calisan_sayisi",
    (1, 5): "firma_telefonu",
    (1, 6): "firma_adresi",
    (1, 7): "banka_sube",
    (1, 8): "iban",
    (1, 9): "ucret",
    (1, 10): "tarihler",
    (1, 11): "gun_sayisi",
}


def ek2_docx_uret(degerler: dict[str, str]) -> bytes:
    """KDYS.FR.0298'i doldurur; imza, kaşe ve tarih kutuları boş kalır."""
    belge = Document(_EK2_SABLON)
    belge.core_properties.author = ""
    belge.core_properties.last_modified_by = ""
    belge.core_properties.title = "EK-2"
    for (tablo, satir), anahtar in EK2_HUCRELERI.items():
        hucre = belge.tables[tablo].cell(satir, 1 if tablo == 0 else 2)
        deger = degerler.get(anahtar, "")
        _yaz(hucre.paragraphs[-1], f": {deger}" if tablo == 0 else deger)
    # Şablonun ikinci sayfa başlığı "Doldurmayınız" der; ilk sayfanın kutusu esas alınır.
    bolum = belge.sections[0]
    ilk, ikinci = bolum.first_page_header.tables[0], bolum.header.tables[0]
    for sira in range(5):
        _yaz(ikinci.cell(sira, 4).paragraphs[0], ilk.cell(sira, 4).text.strip())
    _yaz(ilk.cell(4, 4).paragraphs[0], "1/2")
    _yaz(ikinci.cell(4, 4).paragraphs[0], "2/2")
    cikti = BytesIO()
    belge.save(cikti)
    return cikti.getvalue()
