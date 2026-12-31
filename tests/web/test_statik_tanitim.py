"""W-25: statik tanıtım dışa aktarımı (GitHub Pages)."""

import json
import re
import zipfile
from datetime import date
from io import BytesIO
from pathlib import Path

import pdfplumber
import pytest
from basvurular.management.commands import statik_tanitim
from basvurular.management.commands.statik_tanitim import (
    ISARET,
    baglantilari_denetle,
    disa_aktar,
    docx_guvenli,
    formlari_kapat,
    gizle,
    gizli_denetle,
    pdf_guvenli,
    yeniden_yaz,
)
from basvurular.models import Basvuru
from django.core.management import CommandError, call_command
from PIL import Image

from staj_denetim.pdf_yapisi import sayfa_goruntusu
from staj_denetim.takvim import is_gunleri

D = Basvuru.Durum


@pytest.mark.django_db
def test_kucuk_cikti_goreli_baglantilar_ve_kapali_formlar(
    settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bugunu_sabitle
) -> None:
    bugunu_sabitle(2026, 12, 26)
    settings.MEDIA_ROOT = tmp_path / "medya"
    settings.DEMO_GIRIS = True
    for modul in ("denetim", "tanitim_verisi"):
        monkeypatch.setattr(f"basvurular.{modul}.pdf_donustur", lambda _: None)
    # Küçük veri: incelemede, düzeltmede (dönem stajı, EK-1A) ve stajda birer başvuru.
    monkeypatch.setattr(
        "basvurular.tanitim_verisi.HEDEFLER", [D.INCELEMEDE, D.DUZELTME_BEKLIYOR, D.STAJDA]
    )
    cikti = tmp_path / "site"

    ozet = disa_aktar(cikti)

    assert ozet["ogrenci"] == 3
    assert (cikti / ".nojekyll").exists()
    assert (cikti / "static/basvurular/vendor/three-r170.iife.min.js").is_file()
    sayfalar = {
        yol.relative_to(cikti).as_posix(): yol.read_text(encoding="utf-8")
        for yol in cikti.rglob("*.html")
    }
    index = sayfalar["index.html"]
    # Tanıtım uyarısı yalnız üst şeritte, bir kez; slogan yok.
    assert index.count("sentetik veri, işlemler kapalı") == 1
    assert "<h1>Staj otomasyonu</h1>" in index
    # Yeni başvuru tanıtımda açık: giriş sayfasından ve öğrenci menüsünden aynı sayfaya gidilir.
    assert 'href="ogrenci-yeni/basvuru.html"' in index
    yeni = sayfalar["ogrenci-yeni/basvuru.html"]
    acik = re.search(r"<form[^>]*data-tanitim-acik[^>]*>.*?</form>", yeni, re.S)[0]
    assert " disabled" not in acik and "action=" not in acik and "csrfmiddlewaretoken" not in acik
    assert '<form method="dialog"' in acik  # JS'siz de hiçbir yere gönderilmez
    assert 'id="tanitim-sonuc"' in yeni and 'src="../static/basvurular/tanitim_yeni.js"' in yeni
    # K-38: tarayıcıdaki hesap sunucuyla aynı (yarım gün tam, cumartesi beyana göre).
    gomulu = json.loads(re.search(r'id="tanitim-is-gunleri">(.*?)</script>', yeni)[1])
    for cevap in "EH":
        beklenen = is_gunleri(date(2026, 12, 26), date(2028, 12, 25), cevap == "E")
        assert gomulu[cevap] == [g.isoformat() for g in beklenen]
    assert "2027-10-28" in gomulu["H"] and "2027-01-02" in gomulu["E"]
    assert all(
        'href="../ogrenci-yeni/basvuru.html"' in m
        for ad, m in sayfalar.items()
        if ad.startswith("ogrenci-") and not ad.startswith("ogrenci-yeni")
    )
    assert 'href="komisyon/komisyon-masa.html"' in index
    # W-40: üye ol sayfası kökte, işlevsiz örnek: form hiçbir yere gönderilmez.
    assert 'href="uye-ol.html"' in index
    uye = sayfalar["uye-ol.html"]
    form = re.search(r"<form\b[^>]*>.*?</form>", uye, re.S)[0]
    assert 'onsubmit="return false"' in form and "action=" not in form
    assert "csrfmiddlewaretoken" not in form and "<button disabled" in form
    assert 'href="aydinlatma.html"' in uye and "aydinlatma.html" in sayfalar
    assert index.count('class="durum"') == 3
    assert any("Dönem stajı" in m for ad, m in sayfalar.items() if ad.startswith("ogrenci-1/"))
    for ad, metin in sayfalar.items():
        assert '="/' not in metin and "?v=" not in metin, ad
        assert "csrfmiddlewaretoken" not in metin, ad

    # İnceleme ekranı: PDF çerçevesi göreli dosya, karar formu kapalı, çıkış başa döner.
    incelemede = Basvuru.objects.get(durum=D.INCELEMEDE)
    inceleme = sayfalar[f"komisyon/komisyon-basvuru-{incelemede.pk}.html"]
    pdf = re.search(r'<iframe[^>]*src="([^"#]+)', inceleme)[1]
    assert pdf.startswith("../dosyalar/") and pdf.endswith(".pdf")
    assert (cikti / "komisyon" / pdf).resolve().read_bytes().startswith(b"%PDF")
    form = re.search(r'<form[^>]*id="hoca-kontrolu"[^>]*>', inceleme)[0]
    assert "action=" not in form and 'onsubmit="return false"' in form
    assert '<button disabled name="islem" value="onayla"' in inceleme
    assert '<a class="yan-dugme" href="../index.html">' in inceleme
    assert "Statik tanıtım — sentetik veri, işlemler kapalı" in inceleme
    assert 'title="Tanıtımda kapalı"' in form
    assert 'src="../static/basvurular/tanitim.js"' in inceleme
    # Görünüm değiştirici: her sayfada, bulunulan görünüm işaretli.
    for ad, metin in sayfalar.items():
        assert 'class="tanitim-gecis"' in metin and "#@" not in metin, ad
    assert '<a href="komisyon-masa.html" aria-current="true">Komisyon' in inceleme
    assert re.search(r'<a href="\.\./ogrenci-1/[\w-]+\.html">Öğrenci', inceleme)
    assert '<a href="../index.html">Başa dön' in inceleme
    # Dışa aktarılmayan sayfanın menü ögesi hiç görünmez; soru sayfası dışa aktarılır.
    assert "data-kapali" not in inceleme and "Bildirim tercihi" not in inceleme
    assert 'href="soru.html"' in inceleme and (cikti / "komisyon/soru.html").is_file()

    # Öğrencinin EK-1A formu salt okunur: formdaki her denetim kapalı.
    ek1 = next(metin for ad, metin in sayfalar.items() if ad.endswith("-ek1.html"))
    for form in re.findall(r"<form\b.*?</form>", ek1, re.S):
        denetimler = re.findall(r"<(?:input|select|textarea|button)\b[^>]*>", form)
        assert denetimler and all(" disabled" in d for d in denetimler)
    # Telefonlar (öğrenci, firma, yetkili) son iki hane dışında gizli.
    assert len(re.findall(r'value="0\d{3} ••• •• \d{2}"', ek1)) == 3

    # Liste süzgeci statikte açık: durum seçenekleri o durumun sayfasına gider, "Süz" gizli.
    liste = sayfalar["komisyon/komisyon.html"]
    assert "data-tanitim-suzgec" in liste and '<button hidden type="submit"' in liste
    assert '<option value="STAJDA" data-href="komisyon-durum-STAJDA.html"' in liste
    assert (cikti / "komisyon/komisyon-durum-STAJDA.html").is_file()

    assert baglantilari_denetle(cikti) == []
    # Yayımlanan belgeler: PDF'te metin katmanı yok, DOCX'te T.C. maskeli.
    with pdfplumber.open(cikti / "komisyon" / pdf) as belge:
        assert not (belge.pages[0].extract_text() or "").strip()
    assert list(cikti.glob("dosyalar/*.docx"))
    assert gizli_denetle(cikti, []) == []


def test_yeniden_yaz_goreli_yol_ve_dis_baglantilar() -> None:
    metin = (
        '<a href="/komisyon/?durum=X&amp;s=1#k">a</a><use href="#i-x"/>'
        '<a href="mailto:a@ornek.test">m</a><img src="/static/x.png">'
    )
    hedefler = {"/komisyon/?durum=X&s=1": "komisyon/liste.html", "/static/x.png": "static/x.png"}
    yeni = yeniden_yaz(metin, "komisyon/sayfa.html", hedefler.get)
    assert yeni == (
        '<a href="liste.html#k">a</a><use href="#i-x"/>'
        '<a href="mailto:a@ornek.test">m</a><img src="../static/x.png">'
    )


def test_formlari_kapat_ve_tc_maskesi() -> None:
    metin = formlari_kapat(
        '<form method="post" action="/basvurular/1/gonder/">'
        '<input type="hidden" name="csrfmiddlewaretoken" value="gizli">'
        '<input name="tc_kimlik" value="10000000146"><button>Gönder</button></form>'
        '<form method="post" action="/cikis/"><button class="yan-dugme">Çıkış yap</button></form>'
        "<p>12345678901</p>"
    )
    assert metin == (
        '<form title="Tanıtımda kapalı" onsubmit="return false" aria-disabled="true" method="post">'
        '<input disabled name="tc_kimlik" value="100••••••46"><button disabled>Gönder</button>'
        '</form><a class="yan-dugme" href="/giris/">Çıkış yap</a>'
        "<p>12345678901</p>"  # sağlaması tutmayan sayı olduğu gibi kalır
    )


def test_denetimler_sorunlari_bulur(tmp_path: Path) -> None:
    (tmp_path / "static").mkdir()
    (tmp_path / "static/site.css").write_text('a { background: url("yok.webp") }')
    (tmp_path / "var.html").write_text("")
    (tmp_path / "index.html").write_text(
        '<a href="var.html#x">tamam</a><a href="/kok.html">kök</a><a href="var.html?v=1">s</a>'
        '<a href="eksik.html">eksik</a> anahtar-xyz csrfmiddlewaretoken '
        "biri@gmail.com tanitim-01@ornek.test <td>0532 123 81 50</td>"
    )
    (tmp_path / "dosyalar").mkdir()
    (tmp_path / "dosyalar/paket.xlsx").write_bytes(b"PK")
    assert baglantilari_denetle(tmp_path) == [
        "index.html: /kok.html",
        "index.html: var.html?v=1",
        "index.html: eksik.html",
        "static/site.css: yok.webp",
    ]
    assert sorted(gizli_denetle(tmp_path, ["anahtar-xyz", ""])) == [
        "dosyalar/paket.xlsx: yayımlanmayan dosya türü",
        "index.html: CSRF belirteci",
        "index.html: e-posta gmail.com",
        "index.html: gizli değer",
        "index.html: telefon",
    ]


def _tc_pdf() -> bytes:
    from reportlab.pdfgen.canvas import Canvas

    cikti = BytesIO()
    tuval = Canvas(cikti, pagesize=(595, 842))
    tuval.setFont("Helvetica", 28)
    tuval.drawString(60, 700, "T.C. 10000000146")
    tuval.drawString(60, 600, "Tel 0532 123 81 50")
    tuval.showPage()
    tuval.drawString(60, 700, "Sayfa 2")
    tuval.save()
    return cikti.getvalue()


def _koyu_piksel(pdf: bytes, kutu: tuple[float, ...]) -> int:
    resim = Image.open(BytesIO(sayfa_goruntusu(pdf, 0, 150))).convert("L")
    bolge = resim.crop(tuple(round(k * 150 / 72) for k in kutu))
    return sum(1 for p in bolge.get_flattened_data() if p < 100)


def test_pdf_guvenli_tc_maskeler_damgalar_metin_birakmaz() -> None:
    kaynak = _tc_pdf()
    with pdfplumber.open(BytesIO(kaynak)) as belge:
        b = belge.pages[0].search("10000000146")[0]
        t = belge.pages[0].search("123 81")[0]
    kutu = (b["x0"], b["top"], b["x1"], b["bottom"])
    tel = (t["x0"], t["top"], t["x1"], t["bottom"])

    sonuc = pdf_guvenli(kaynak)

    with pdfplumber.open(BytesIO(sonuc)) as belge:
        assert len(belge.pages) == 2
        assert not any((s.extract_text() or "").strip() for s in belge.pages)
    # Rakamların yerinde maske: koyu piksel belirgin azalır.
    assert _koyu_piksel(sonuc, kutu) < _koyu_piksel(kaynak, kutu) * 0.7
    assert _koyu_piksel(sonuc, tel) < _koyu_piksel(kaynak, tel) * 0.5
    # Damga: sayfa ortasında kırmızımsı pikseller.
    resim = Image.open(BytesIO(sayfa_goruntusu(sonuc, 1, 72))).convert("RGB")
    assert any(r > g + 25 for r, g, _ in resim.get_flattened_data())


def test_docx_guvenli_ve_belge_denetimi(tmp_path: Path) -> None:
    cikti = BytesIO()
    with zipfile.ZipFile(cikti, "w") as arsiv:
        arsiv.writestr("word/document.xml", "<w:t>T.C. 10000000146</w:t>")
    docx = cikti.getvalue()
    assert docx_guvenli(docx) != docx
    (tmp_path / "ham.docx").write_bytes(docx)
    (tmp_path / "temiz.docx").write_bytes(docx_guvenli(docx))
    (tmp_path / "ham.pdf").write_bytes(_tc_pdf())
    (tmp_path / "temiz.pdf").write_bytes(pdf_guvenli(_tc_pdf()))
    assert gizli_denetle(tmp_path, []) == ["ham.docx: T.C. kimlik no", "ham.pdf: T.C. kimlik no"]


def test_gizle_telefon_ve_tc() -> None:
    assert gizle("0532 123 81 50 · 05321238150 · 216 555 46 21") == (
        "0532 ••• •• 50 · 0532•••••50 · 216 ••• •• 21"
    )
    # Öğrenci no (12 hane), tarih ve evrak no telefon sanılmaz.
    assert gizle("202313709902 01.02.2027 2026/0003") == "202313709902 01.02.2027 2026/0003"
    assert gizle("10000000146") == "100••••••46"


def test_komut_ortam_ve_klasor_korumalari(
    settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings.DEBUG = settings.DEMO_GIRIS = False
    with pytest.raises(CommandError, match="DEBUG"):
        call_command("statik_tanitim", cikti=tmp_path / "site")
    settings.DEBUG = True

    # .git içeren klasör (gh-pages worktree'si) reddedilir, dokunulmaz.
    depo = tmp_path / "depo"
    (depo / ".git").mkdir(parents=True)
    (depo / ISARET).touch()
    with pytest.raises(CommandError, match=".git"):
        call_command("statik_tanitim", cikti=depo)
    assert (depo / ".git").is_dir()

    # Öz-denetimden geçmeyen çıktı silinir.
    def sizdir(cikti: Path) -> dict[str, object]:
        (cikti / "index.html").write_text("05321238150")
        raise CommandError("Statik çıktı denetimi")

    monkeypatch.setattr(statik_tanitim, "gecici_ortamda_aktar", sizdir)
    with pytest.raises(CommandError):
        call_command("statik_tanitim", cikti=tmp_path / "site")
    assert not (tmp_path / "site").exists()
