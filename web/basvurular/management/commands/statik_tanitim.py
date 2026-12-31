"""W-25: tanıtım verisiyle çalışan sistemin gezilebilir statik anlık görüntüsü (GitHub Pages).

Geçici bir veritabanına `ornek_veri --tanitim` kurulur, Django test istemcisiyle komisyon ve
birkaç öğrenci olarak gezilir; sayfalar göreli bağlantılı HTML olarak yazılır, formlar kapatılır.
"""

import html
import json
import mimetypes
import posixpath
import re
import shutil
import zipfile
from argparse import ArgumentParser
from collections import deque
from collections.abc import Callable
from datetime import timedelta
from io import BytesIO, StringIO
from math import atan2, degrees, hypot
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urljoin, urlsplit

import pdfplumber
from django.apps import apps
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.template.loader import render_to_string
from django.test import Client, override_settings
from django.urls import Resolver404, resolve, reverse
from django.utils import timezone
from PIL import Image, ImageDraw, ImageFont

from staj_denetim.kurallar.tarihler import BASVURU_SURESI_GUN, STAJ_IS_GUNU
from staj_denetim.pdf_yapisi import sayfa_goruntusu
from staj_denetim.takvim import is_gunleri

from ...belgeler import pdf_kucuk_resim
from ...models import STAJ_BURO_EPOSTA, Basvuru, Kullanici

# Statik sürümde gezilen görünümler; diğer iç bağlantılar (çıkış, yönetim…) başa döner.
SAYFALAR = {
    "anasayfa", "ana_masa", "komisyon", "buro_secim", "aktar_secim", "komisyon_basvuru_ayrinti",
    "defter_incele", "basvurularim", "basvuru_ayrinti", "ek1_formu", "ek2_formu",
    "aydinlatma_metni", "soru_sor", "basvuru_duzenle", "komisyon_sorulari", "sorularim",
    "soru_ayrinti", "sss", "bilgi", "komisyon_talepleri", "komisyon_talep", "talep_ac",
    "rapor_bildir",
}
DOSYALAR = {"belge_indir", "defter_sayfa", "buro_paket_indir", "aktar_paket_indir"}
# Masada farklı aşamalar görünsün; dönem stajı (EK-1A) olan öne alınır.
OGRENCI_DURUMLARI = (
    Basvuru.Durum.DUZELTME_BEKLIYOR,
    Basvuru.Durum.INCELEMEDE,
    Basvuru.Durum.BUROYA_GONDERILDI,
    Basvuru.Durum.STAJDA,
    Basvuru.Durum.TAMAMLANDI,
    Basvuru.Durum.REDDEDILDI,
)
YENI = "ogrenci-yeni/basvuru.html"  # tanıtımda açık tek form: yeni başvuru (W-30)
BILGI = "bilgi.html"  # girişsiz "Staj bilgileri" sayfası (K-38)
# Girişsiz kök sayfalar; üye ol formu statikte işlevsiz örnektir (W-40), veri göndermez.
KOK_SAYFALAR = {"bilgi": BILGI, "uye_ol": "uye-ol.html", "aydinlatma_metni": "aydinlatma.html"}
SUZGEC = "data-tanitim-suzgec"  # komisyon listesi süzgeci: statikte tarayıcıda çalışır
ACIK = "data-tanitim-acik"  # bu işaretli form kapatılmaz; gönderimi tarayıcıda canlandırılır
ISARET = ".nojekyll"  # GitHub Pages Jekyll'i atlasın; aynı zamanda "bu klasörü biz yazdık" işareti
_BAGLANTI = re.compile(r'\b(href|src|action)="([^"]*)"')
_CSS_URL = re.compile(r"""url\(\s*["']?([^"')]+)""")
# Dışa aktarılmayan sayfaya giden menü ögesi (ör. yönetimdeki bildirim tercihi) hiç görünmez.
_KAPALI_OGE = re.compile(r'<li><a href="#" data-kapali[^>]*>.*?</a></li>', re.S)
_FORM = re.compile(r"<form\b[^>]*>.*?</form>", re.S)
_CSRF = re.compile(r'<input type="hidden" name="csrfmiddlewaretoken"[^>]*>')
_EPOSTA = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
_TC = re.compile(r"(?<![0-9A-Za-z])[1-9]\d{10}(?![0-9A-Za-z])")
# Sabit ya da cep telefonu (0532 123 45 67, 05321234567, 216 555 46 21); PDF'te satır kırılabilir.
_TEL = re.compile(r"(?<![\d•])0?[2-5]\d{2}\s?\d{3}\s?\d{2}\s?\d{2}(?!\d)")
DOSYA_UZANTILARI = {".pdf", ".docx", ".png"}  # başka tür (xlsx, zip…) yayımlanmaz
# Bilgi sayfasındaki resmî üniversite bağlantıları (belge, takvim, bölüm sitesi): yalnız bağlantı.
RESMI = re.compile(r"https://([\w-]+\.)*balikesir\.edu\.tr(/|$)")
_DIS = ("#", "mailto:", "tel:", "data:", "javascript:")
KAPALI = ""  # hedef bulucunun "bu adres dışa aktarılmadı" yanıtı
NOT = "Tanıtımda kapalı"
_SERIT = "<span>Sentetik verilerle çalışan tanıtım sürümü</span>"
DAMGA = "ÖRNEK — SENTETİK TANITIM VERİSİ"
_YAZI_TIPI = (
    Path(__file__).resolve().parents[2] / "static/basvurular/fonts/SchibstedGrotesk-wght.woff2"
)
_DPI = 150
_KUTU = ("x0", "top", "x1", "bottom")


def _tc_gecerli(s: str) -> bool:
    d = [int(c) for c in s]
    return (7 * sum(d[0:9:2]) - sum(d[1:8:2])) % 10 == d[9] and sum(d[:10]) % 10 == d[10]


def formlari_kapat(metin: str) -> str:
    """POST/GET formları çalışmaz: denetimler kapalı, çıkış formu başa dönen bağlantı olur."""
    cikis = reverse("cikis")

    def kapat(m: re.Match[str]) -> str:
        form = _CSRF.sub("", m.group(0))
        if ACIK in form.split(">", 1)[0]:
            return form
        if 'class="suzgec"' in form.split(">", 1)[0] and '<select name="durum"' in form:
            return _suzgeci_ac(form)
        if f'action="{cikis}"' in form:
            dugme = re.search(r"<button[^>]*>(.*?)</button>", form, re.S)
            return f'<a class="yan-dugme" href="{reverse("giris")}">{dugme.group(1)}</a>'
        form = re.sub(r'\saction="[^"]*"', "", form, count=1)
        form = form.replace(
            "<form", f'<form title="{NOT}" onsubmit="return false" aria-disabled="true"', 1
        )
        return re.sub(r"<(button|input|select|textarea)\b", r"<\1 disabled", form)

    metin = _FORM.sub(kapat, metin)
    metin = metin.replace(_SERIT, _gecis_seridi())
    # Kapalı düğme ve bağlantılara tıklanınca not gösteren betik yalnız statik çıktıda.
    betik = f'<script src="{settings.STATIC_URL}basvurular/tanitim.js" defer></script>'
    return gizle(metin.replace("</head>", betik + "</head>"))


def _suzgeci_ac(form: str) -> str:
    """Liste süzgeci tarayıcıda çalışır (tanitim.js): durum seçimi o durumun dışa aktarılmış
    sayfasına gider (data-href yeniden yazılır, sayfa gezilir); diğer alanlar satırları süzer."""
    liste = reverse("komisyon")
    form = form.replace("<form", f'<form {SUZGEC} onsubmit="return false"', 1)
    form = re.sub(
        r'(<select name="durum"[^>]*>.*?</select>)',
        lambda s: re.sub(
            r'<option value="(\w*)"', rf'<option value="\1" data-href="{liste}?durum=\1"', s[1]
        ),
        form, count=1, flags=re.S,
    )
    # Süzme anında olur: "Süz" düğmesi gereksiz.
    return re.sub(r'<button type="submit"', "<button hidden type=\"submit\"", form, count=1)


def _gecis_seridi() -> str:
    """Görünüm değiştirici; "#@ad" yer tutucuları tüm sayfalar gezildikten sonra doldurulur."""
    return (
        '<span class="tanitim-not">Statik tanıtım — sentetik veri, işlemler kapalı</span>'
        # Şerit bir <p>: içinde <nav> olursa tarayıcı paragrafı kapatır, o yüzden span.
        '<span class="tanitim-gecis" role="navigation" aria-label="Tanıtım görünümü">'
        '<a href="#@komisyon">Komisyon <span>görünümü</span></a>'
        '<a href="#@ogrenci">Öğrenci <span>görünümü</span></a>'
        '<a href="#@bas">Başa dön</a></span>'
    )


def gecisleri_bagla(cikti: Path, adresler: dict[str, str]) -> None:
    """Yer tutucuları sayfaya göreli adrese çevirir, bulunulan görünümü işaretler."""
    for yol in cikti.rglob("*.html"):
        dosya = yol.relative_to(cikti).as_posix()
        metin = yol.read_text(encoding="utf-8")
        gorunum = {"komisyon": "komisyon", ".": "bas"}.get(dosya.split("/")[0], "ogrenci")
        if dosya == "index.html" or dosya in KOK_SAYFALAR.values():
            gorunum = "bas"
        for ad, hedef in adresler.items():
            goreli = posixpath.relpath(hedef, posixpath.dirname(dosya) or ".")
            secili = ' aria-current="true"' if ad == gorunum else ""
            metin = metin.replace(f'href="#@{ad}"', f'href="{html.escape(goreli)}"{secili}')
        yol.write_text(metin, encoding="utf-8")


def _tel_maskesi(m: re.Match[str]) -> str:
    on, son, k, cikti = 4 if m[0][0] == "0" else 3, sum(c.isdigit() for c in m[0]) - 2, 0, []
    for c in m[0]:
        if c.isdigit():
            c, k = (c if k < on or k >= son else "•"), k + 1
        cikti.append(c)
    return "".join(cikti)


def gizle(metin: str) -> str:
    """Sentetik T.C. ve telefon gerçek biriyle çakışabilir: yayımlanmaz (hane sayısı korunur)."""
    metin = _TC.sub(lambda t: t[0][:3] + "•" * 6 + t[0][-2:] if _tc_gecerli(t[0]) else t[0], metin)
    return _TEL.sub(_tel_maskesi, metin)


def _gizli_haneler(metin: str) -> list[bool]:
    """`metin`deki her hane için `gizle` onu saklıyor mu."""
    return [g == "•" for m, g in zip(metin, gizle(metin), strict=True) if m.isdigit()]


def _acik_veri(metin: str) -> str | None:
    if any(_tc_gecerli(t) for t in _TC.findall(metin)):
        return "T.C. kimlik no"
    return "telefon" if _TEL.search(metin) else None


def damgala(resim: Image.Image) -> Image.Image:
    """Sayfaya çapraz, yarı saydam "örnek" damgası: resmî belge sanılmasın."""
    en, boy = resim.size
    yazi = ImageFont.truetype(str(_YAZI_TIPI), int(hypot(en, boy) / 20))
    sol, ust, sag, alt = yazi.getbbox(DAMGA)
    serit = Image.new("RGBA", (sag - sol + 40, alt - ust + 40))
    ImageDraw.Draw(serit).text((20 - sol, 20 - ust), DAMGA, font=yazi, fill=(190, 30, 30, 64))
    serit = serit.rotate(degrees(atan2(boy, en)), expand=True, resample=Image.Resampling.BICUBIC)
    katman = Image.new("RGBA", resim.size)
    katman.paste(serit, ((en - serit.width) // 2, (boy - serit.height) // 2))
    return Image.alpha_composite(resim.convert("RGBA"), katman).convert("RGB")


def pdf_guvenli(pdf: bytes) -> bytes:
    """T.C. ve telefon haneleri görüntüde • olur, sayfalar damgalanır; metin katmanı kalmaz."""
    olcek = _DPI / 72
    sayfalar = []
    with pdfplumber.open(BytesIO(pdf)) as belge:
        for no, sayfa in enumerate(belge.pages):
            resim = Image.open(BytesIO(sayfa_goruntusu(pdf, no, _DPI))).convert("RGB")
            cizim = ImageDraw.Draw(resim)
            for desen in (_TC, _TEL):
                for bulgu in sayfa.search(desen.pattern, regex=True):
                    haneler = [c for c in bulgu["chars"] if c["text"].isdigit()]
                    for c, gizli in zip(haneler, _gizli_haneler(bulgu["text"]), strict=False):
                        if not gizli:
                            continue
                        # Her gizli hane yerinde beyazlanır ve ortasına • konur: düzen bozulmaz.
                        x0, ust, x1, alt = (round(c[k] * olcek) for k in _KUTU)
                        cizim.rectangle((x0, ust, x1, alt), fill="white")
                        r = max(1, (x1 - x0) // 5)
                        ox, oy = (x0 + x1) // 2, (ust + alt) // 2 + r
                        cizim.ellipse((ox - r, oy - r, ox + r, oy + r), fill="black")
            sayfalar.append(damgala(resim))
    cikti = BytesIO()
    sayfalar[0].save(cikti, "PDF", save_all=True, append_images=sayfalar[1:], resolution=_DPI)
    return cikti.getvalue()


def _docx_metinleri(veri: bytes) -> list[str]:
    with zipfile.ZipFile(BytesIO(veri)) as arsiv:
        return [
            "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", arsiv.read(ad).decode()))
            for ad in arsiv.namelist() if ad.endswith(".xml")
        ]


def docx_guvenli(veri: bytes) -> bytes:
    """DOCX'teki T.C. ve telefonlar maskelenir (dönüştürücü yokken üretilen form DOCX kalır)."""
    cikti = BytesIO()
    with zipfile.ZipFile(BytesIO(veri)) as kaynak, zipfile.ZipFile(cikti, "w") as hedef:
        for bilgi in kaynak.infolist():
            icerik = kaynak.read(bilgi)
            if bilgi.filename.endswith(".xml"):
                icerik = gizle(icerik.decode()).encode()
            hedef.writestr(bilgi, icerik)
    return cikti.getvalue()


def _belgeyi_guvenli_yap(uzanti: str, icerik: bytes) -> bytes:
    return {".pdf": pdf_guvenli, ".docx": docx_guvenli}[uzanti](icerik)


def yeniden_yaz(metin: str, dosya: str, hedef_bul: Callable[[str], str | None]) -> str:
    """href/src/action adreslerini çıktı köküne göre `dosya`dan göreli yollara çevirir."""

    def degistir(m: re.Match[str]) -> str:
        ad, deger = m.groups()
        adres = html.unescape(deger)
        if not adres or adres.startswith(_DIS) or "://" in adres:
            return m.group(0)
        govde, diyez, parca = adres.partition("#")
        hedef = hedef_bul(govde)
        if hedef is None:
            return m.group(0)
        if hedef == KAPALI:
            return f'{ad}="#" data-kapali title="{NOT}"'
        yeni = posixpath.relpath(hedef, posixpath.dirname(dosya) or ".") + diyez + parca
        return f'{ad}="{html.escape(yeni)}"'

    return _BAGLANTI.sub(degistir, metin)


def _ad(url: str) -> str:
    parca = urlsplit(url)
    return re.sub(r"\W+", "-", f"{parca.path}{parca.query}").strip("-") or "ana"


class _Gezgin:
    def __init__(self, cikti: Path) -> None:
        self.cikti = cikti
        self.sayfalar: dict[tuple[str, str], str] = {}  # (kişi, url) → çıktı yolu
        self.dosyalar: dict[str, str] = {}  # belge yolu → çıktı yolu (kişiler ortak)
        self.kuyruk: deque[tuple[str, str, str]] = deque()

    def gez(self, kisi: str, kullanici: Kullanici, tohumlar: list[str]) -> str:
        istemci = Client(HTTP_HOST="localhost")
        istemci.force_login(kullanici)
        ilk = [self.hedef(kisi, istemci, url) for url in tohumlar][0]
        while self.kuyruk:
            dosya, url, metin = self.kuyruk.popleft()
            metin = _KAPALI_OGE.sub("", yeniden_yaz(
                formlari_kapat(metin),
                dosya,
                lambda adres, url=url: self.hedef(kisi, istemci, urljoin(url, adres)),
            ))
            self._yaz(dosya, metin.encode())
        return ilk

    def _yaz(self, dosya: str, icerik: bytes) -> None:
        yol = self.cikti / dosya
        yol.parent.mkdir(parents=True, exist_ok=True)
        yol.write_bytes(icerik)

    def hedef(self, kisi: str, istemci: Client, url: str) -> str:
        parca = urlsplit(url)
        statik = urlsplit(settings.STATIC_URL).path
        if parca.path.startswith(statik):
            return "static/" + parca.path.removeprefix(statik)
        try:
            ad = resolve(parca.path).url_name
        except Resolver404:
            return KAPALI
        if ad == "giris":
            return "index.html"  # "Başa dön" ve çıkış
        if ad == "basvuru_yeni":
            return YENI
        if ad in DOSYALAR:
            return self._dosya(istemci, parca.path)
        if ad not in SAYFALAR:
            return KAPALI
        anahtar = (kisi, parca.path + (f"?{parca.query}" if parca.query else ""))
        if anahtar not in self.sayfalar:
            self.sayfalar[anahtar] = KAPALI  # yönlendirme döngüsüne ve hatalı yanıta karşı
            yanit = istemci.get(anahtar[1])
            if yanit.status_code == 302:
                self.sayfalar[anahtar] = self.hedef(kisi, istemci, urljoin(url, yanit.url))
            elif yanit.status_code == 200:
                dosya = f"{kisi}/{_ad(anahtar[1])}.html"
                self.sayfalar[anahtar] = dosya
                self.kuyruk.append((dosya, anahtar[1], yanit.content.decode()))
        return self.sayfalar[anahtar]

    def _dosya(self, istemci: Client, yol: str) -> str:
        eslesme = resolve(yol)
        if yol not in self.dosyalar and eslesme.url_name == "defter_sayfa":
            # Küçük resim uygulamadan değil, maskeli ve damgalı PDF'ten çizilir.
            pdf = self._dosya(istemci, reverse("belge_indir", args=[eslesme.kwargs["belge_id"]]))
            self.dosyalar[yol] = KAPALI
            if pdf.endswith(".pdf"):
                self.dosyalar[yol] = f"dosyalar/{_ad(yol)}.png"
                png = pdf_kucuk_resim((self.cikti / pdf).read_bytes(), eslesme.kwargs["sayfa_no"])
                self._yaz(self.dosyalar[yol], png)
        if yol not in self.dosyalar:
            yanit = istemci.get(yol)
            if yanit.status_code != 200:
                self.dosyalar[yol] = KAPALI
                return KAPALI
            icerik = b"".join(yanit.streaming_content) if yanit.streaming else yanit.content
            yanit.close()
            ozgun = re.search(r'filename="?([^";]+)', yanit.get("Content-Disposition", ""))
            uzanti = Path(ozgun[1]).suffix if ozgun else ""
            tur = yanit["Content-Type"].split(";")[0]
            uzanti = (uzanti or mimetypes.guess_extension(tur) or "").lower()
            if uzanti not in DOSYA_UZANTILARI - {".png"}:
                self.dosyalar[yol] = KAPALI
                return KAPALI
            dosya = f"dosyalar/{_ad(yol)}{uzanti}"
            self._yaz(dosya, _belgeyi_guvenli_yap(uzanti, icerik))
            self.dosyalar[yol] = dosya
        return self.dosyalar[yol]


def yeni_basvuru_sayfasi(gezgin: _Gezgin, sonraki: str) -> None:
    """Boş bir taslağın EK-1 formu, açık ve gönderimi tarayıcıda canlandırılan sayfa olarak.

    Sunucu yok: tanitim_yeni.js tarih, iş günü ve son başvuru gününe bakıp sonucu gösterir.
    """
    ogrenci = Kullanici.objects.create_user(
        "tanitim-yeni@ornek.test", ogrenci_no="202313709999", first_name="Ece", last_name="Yeni"
    )
    basvuru = Basvuru.objects.create(ogrenci=ogrenci, staj_turu=Basvuru.StajTuru.ZORUNLU_1)
    istemci = Client(HTTP_HOST="localhost")
    istemci.force_login(ogrenci)
    metin = istemci.get(reverse("ek1_formu", args=[basvuru.pk])).content.decode()
    metin = re.sub(r'<a class="geri"[^>]*>.*?</a>', "", metin, flags=re.S)
    metin = metin.replace("<h1>EK-1 formu</h1>", "<h1>Yeni başvuru</h1>", 1)
    metin = metin.replace(
        '<form method="post" novalidate class="form ek1-form">',
        # method="dialog": JS çalışmasa da form hiçbir yere gönderilmez.
        f'<form method="dialog" {ACIK} class="form ek1-form">', 1,
    )
    bugun = timezone.localdate()
    # shortcut: iş günleri dışa aktarım gününden 2 yıl ileriye kadar; sonrası sayılmaz.
    son = bugun + timedelta(days=730)
    # K-38: sunucuyla aynı hesap; cumartesi beyanına göre JS iki listeden birini seçer.
    gunler: dict[str, object] = {
        cevap: [g.isoformat() for g in is_gunleri(bugun, son, cevap == "E")] for cevap in "EH"
    }
    # K4: sınırlar da sunucudan gelir (madde 26 ve 21); JS kendi sayısını yazmaz.
    gunler |= {"is_gunu": STAJ_IS_GUNU, "sure": BASVURU_SURESI_GUN}
    goreli = posixpath.relpath(sonraki, posixpath.dirname(YENI))
    sonuc = render_to_string(
        "basvurular/_tanitim_yeni_sonuc.html",
        {"sonraki": goreli, "bas": posixpath.relpath("index.html", posixpath.dirname(YENI))},
    )
    metin = metin.replace(
        '<div class="form-sayfa">',
        sonuc + f'<script type="application/json" id="tanitim-is-gunleri">{json.dumps(gunler)}'
        '</script><div class="form-sayfa">', 1,
    )
    betik = f'<script src="{settings.STATIC_URL}basvurular/tanitim_yeni.js" defer></script>'
    metin = formlari_kapat(metin.replace("</head>", betik + "</head>"))
    sayfalar = {"basvuru_yeni": YENI, "basvurularim": sonraki, "anasayfa": sonraki}
    # Aydınlatma ve soru sayfası, "sonraki" ile aynı örnek öğrencinin kabuğunda açılır.
    ayni_kisi = sonraki.split("/")[0]
    for (kisi, url), cikti in gezgin.sayfalar.items():
        ad = resolve(urlsplit(url).path).url_name
        if kisi == ayni_kisi and cikti and ad in {"aydinlatma_metni", "soru_sor", "sss"}:
            sayfalar.setdefault(ad, cikti)

    def hedef(adres: str) -> str | None:
        if not adres.startswith("/"):
            return None  # sonuç bölümündeki bağlantılar zaten göreli
        statik = urlsplit(settings.STATIC_URL).path
        if adres.startswith(statik):
            return "static/" + adres.removeprefix(statik)
        try:
            ad = resolve(urlsplit(adres).path).url_name
        except Resolver404:
            return KAPALI
        return "index.html" if ad == "giris" else sayfalar.get(ad, KAPALI)

    gezgin._yaz(YENI, _KAPALI_OGE.sub("", yeniden_yaz(metin, YENI, hedef)).encode())


def baglantilari_denetle(cikti: Path) -> list[str]:
    """Kırık iç bağlantı, kökten (/) başlayan ya da sorgu dizgili yol bulur."""
    sorunlar = []
    for yol in sorted(cikti.rglob("*")):
        if yol.suffix not in {".html", ".css"}:
            continue
        metin = yol.read_text(encoding="utf-8")
        adresler = [html.unescape(d) for _, d in _BAGLANTI.findall(metin)]
        adresler += _CSS_URL.findall(metin)
        for adres in adresler:
            if adres.startswith(_DIS) or RESMI.match(adres):
                continue
            govde = adres.split("#")[0]
            hedef = (yol.parent / govde).resolve()
            if (
                "://" in adres or adres.startswith("/") or "?" in govde
                or not hedef.is_file() or cikti.resolve() not in hedef.parents
            ):
                sorunlar.append(f"{yol.relative_to(cikti)}: {adres}")
    return sorunlar


def gizli_denetle(cikti: Path, yasaklar: list[str]) -> list[str]:
    """Anahtar, şifre, CSRF, sentetik olmayan e-posta, açık T.C./telefon ya da bilinmeyen dosya."""
    sorunlar = []
    for yol in sorted(y for y in cikti.rglob("*") if y.is_file()):
        ad = yol.relative_to(cikti)
        if ad.parts[0] == "dosyalar" and yol.suffix not in DOSYA_UZANTILARI:
            sorunlar.append(f"{ad}: yayımlanmayan dosya türü")
        if yol.suffix in {".pdf", ".docx"}:
            if yol.suffix == ".pdf":
                with pdfplumber.open(yol) as belge:
                    metinler = [s.extract_text() or "" for s in belge.pages]
            else:
                metinler = _docx_metinleri(yol.read_bytes())
            sorunlar += [f"{ad}: {bulgu}" for m in metinler if (bulgu := _acik_veri(m))][:1]
            continue
        if yol.suffix not in {".html", ".css", ".js", ".txt", ".json"}:
            continue
        metin = yol.read_text(encoding="utf-8", errors="replace")
        sorunlar += [f"{ad}: gizli değer" for y in yasaklar if y and y in metin]
        if "csrfmiddlewaretoken" in metin:
            sorunlar.append(f"{ad}: CSRF belirteci")
        if yol.suffix == ".html":
            if bulgu := _acik_veri(metin):
                sorunlar.append(f"{ad}: {bulgu}")
            sorunlar += [
                f"{ad}: e-posta {alan}"
                for alan in {m[1] for m in _EPOSTA.finditer(metin) if m[0] != STAJ_BURO_EPOSTA}
                if not alan.endswith((".test", ".invalid"))
            ]
    return sorunlar


def disa_aktar(cikti: Path) -> dict[str, object]:
    """Hazır (boş ya da tanıtım verili) veritabanından statik siteyi `cikti` altına yazar."""
    cikis = StringIO()
    call_command("ornek_veri", tanitim=True, stdout=cikis)
    sifreler = re.findall(r"geçici şifre: (\S+)", cikis.getvalue())

    shutil.copytree(
        Path(apps.get_app_config("basvurular").path) / "static", cikti / "static",
        dirs_exist_ok=True,
    )
    gezgin = _Gezgin(cikti)
    komisyon = Kullanici.objects.get(email="komisyon@ornek.test")
    tohumlar = [
        reverse(ad)
        for ad in (
            "ana_masa", "komisyon", "buro_secim", "aktar_secim", "komisyon_sorulari",
            "komisyon_talepleri",
        )
    ]
    tohumlar += [
        reverse("komisyon_basvuru_ayrinti", args=[pk])
        for pk in Basvuru.objects.order_by("pk").values_list("pk", flat=True)
    ]
    komisyon_adresi = gezgin.gez("komisyon", komisyon, tohumlar)

    tanitim = Basvuru.objects.filter(ogrenci__email__startswith="tanitim-").select_related(
        "ogrenci"
    )
    ogrenciler = []
    for sira, durum in enumerate(OGRENCI_DURUMLARI, start=1):
        basvuru = min(
            tanitim.filter(durum=durum),
            key=lambda b: (b.staj_turu != Basvuru.StajTuru.DONEM, b.pk),
            default=None,
        )
        if basvuru is None:
            continue
        adres = gezgin.gez(f"ogrenci-{sira}", basvuru.ogrenci, [reverse("basvurularim")])
        ogrenciler.append({
            "ad": basvuru.ogrenci.get_full_name(),
            "durum": basvuru.get_durum_display(),
            "durum_kodu": basvuru.durum,
            "adres": adres,
        })

    sonraki = next(
        (o["adres"] for o in ogrenciler if o["durum_kodu"] == Basvuru.Durum.INCELEMEDE),
        ogrenciler[0]["adres"] if ogrenciler else "index.html",
    )
    yeni_basvuru_sayfasi(gezgin, sonraki)

    giris = render_to_string(
        "basvurular/statik_giris.html",
        {
            "komisyon_adresi": komisyon_adresi,
            "ogrenciler": ogrenciler,
            "yeni_adresi": YENI,
            "DEMO_GIRIS": True,  # istek yok: bağlam işlemcisi çalışmaz, şerit yine çıksın
        },
    )
    statik = urlsplit(settings.STATIC_URL).path
    koktekiler = {reverse("giris"): "index.html"} | {
        reverse(ad): dosya for ad, dosya in KOK_SAYFALAR.items()
    }

    def kok_hedef(adres: str) -> str | None:
        if adres.startswith(statik):
            return "static/" + adres.removeprefix(statik)
        return koktekiler.get(adres)

    # Girişsiz sayfalar giriş sayfasının yanında, kökte.
    for ad, dosya in KOK_SAYFALAR.items():
        sayfa = Client(HTTP_HOST="localhost").get(reverse(ad)).content.decode()
        gezgin._yaz(dosya, yeniden_yaz(formlari_kapat(sayfa), dosya, kok_hedef).encode())
    gezgin._yaz("index.html", yeniden_yaz(formlari_kapat(giris), "index.html", kok_hedef).encode())
    gecisleri_bagla(cikti, {
        "komisyon": komisyon_adresi,
        "ogrenci": ogrenciler[0]["adres"] if ogrenciler else "index.html",
        "bas": "index.html",
    })
    (cikti / ISARET).touch()

    yasaklar = [
        settings.SECRET_KEY, settings.TC_KIMLIK_KEY, "TC_KIMLIK_ANAHTARI", "SECRET_KEY", *sifreler,
    ]
    sorunlar = baglantilari_denetle(cikti) + gizli_denetle(cikti, yasaklar)
    if sorunlar:
        raise CommandError("Statik çıktı denetimi:\n" + "\n".join(sorunlar[:50]))
    return {
        "sayfa": len(list(cikti.rglob("*.html"))),
        "ogrenci": len(ogrenciler),
        "bayt": sum(y.stat().st_size for y in cikti.rglob("*") if y.is_file()),
    }


def gecici_ortamda_aktar(cikti: Path) -> dict[str, object]:
    """Geliştirme veritabanına ve medyasına dokunmadan: bellek içi geçici veritabanı."""
    eski_ad = connection.creation.create_test_db(verbosity=0, autoclobber=True, serialize=False)
    try:
        with TemporaryDirectory() as medya, override_settings(
            MEDIA_ROOT=medya,
            DEMO_GIRIS=True,
            BOT_DIZIN_YOLU=Path(medya) / "bot.sqlite3",  # geliştirme dizinine dokunulmaz
            STORAGES={
                **settings.STORAGES,
                "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
            },
        ):
            return disa_aktar(cikti)
    finally:
        connection.creation.destroy_test_db(eski_ad, verbosity=0)


class Command(BaseCommand):
    help = "Tanıtım verisiyle sistemin statik anlık görüntüsünü üretir (GitHub Pages için)."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--cikti", required=True, type=Path, help="Çıktı klasörü")

    def handle(self, *args: object, cikti: Path, **options: object) -> None:
        if not (settings.DEBUG or settings.DEMO_GIRIS):
            raise CommandError("statik tanıtım yalnız DEBUG ya da DEMO_GIRIS açıkken üretilir")
        cikti = cikti.resolve()
        # Yayın klasörü bir git deposu/worktree'si olabilir: ona hiç yazılmaz, silinmez.
        if (cikti / ".git").exists():
            raise CommandError(f"{cikti} içinde .git var; boş bir klasöre üretip kopyalayın.")
        if cikti.exists() and any(cikti.iterdir()):
            if not (cikti / ISARET).exists():
                raise CommandError(f"{cikti} boş değil ve bu komutun çıktısı değil.")
            shutil.rmtree(cikti)
        cikti.mkdir(parents=True, exist_ok=True)
        try:
            ozet = gecici_ortamda_aktar(cikti)
        except BaseException:
            shutil.rmtree(cikti)  # denetimden geçmeyen (sızıntılı olabilecek) çıktı kalmasın
            raise
        self.stdout.write(
            self.style.SUCCESS(
                f"{cikti}: {ozet['sayfa']} sayfa, {ozet['ogrenci']} öğrenci, "
                f"{ozet['bayt'] / 1e6:.1f} MB. Bağlantı ve gizli bilgi denetimi temiz."
            )
        )
