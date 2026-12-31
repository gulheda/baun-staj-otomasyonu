"""W-19: öğrenci ekranı — durumdan türetilen tek iş, tek düğme ve masadaki dosya."""

import json
import re
from datetime import date, timedelta
from pathlib import Path

import pytest
from basvurular.forms import _DOSYA_KURALLARI
from basvurular.models import Basvuru, Belge, Ek1Formu, HocaKontrolu, Kullanici
from basvurular.ogrenci_masa import ogrenci_masasi
from django.test import Client
from django.urls import reverse
from django.utils import timezone

D = Basvuru.Durum
UYGULAMA = Path(__file__).resolve().parents[2] / "web" / "basvurular"
pytestmark = pytest.mark.django_db


def _basvuru(ogrenci: Kullanici, durum: str, *belgeler: str) -> Basvuru:
    basvuru = Basvuru.objects.create(
        ogrenci=ogrenci, durum=durum, staj_turu=Basvuru.StajTuru.ZORUNLU_1,
        firma_adi="Kuzey Yazılım",
        baslangic_tarihi=date(2026, 8, 3),
        bitis_tarihi=date(2026, 8, 28),
    )
    for tur in belgeler:
        Belge.objects.create(
            basvuru=basvuru, tur=tur, dosya=f"{tur}.pdf", ozgun_ad=f"{tur}.pdf", boyut=1,
            sha256="0" * 64, yukleyen=ogrenci,
        )
    return basvuru


def _ek1(basvuru: Basvuru) -> None:
    Ek1Formu.objects.create(
        basvuru=basvuru, ogrenci_no="202313709045", ad_soyad="Ayşe Yılmaz",
        tc_kimlik="10000000146", telefon="0532 123 45 67", firma_adi="Kuzey Yazılım",
        firma_telefonu="0266 111 22 33", yetkili_telefon="0266 444 55 66",
        calisan_sayisi=5, muhendis_sayisi=2, baslangic=date(2026, 8, 3), bitis=date(2026, 8, 28),
    )


URETILEN, IMZALI = Belge.Tur.EK1_URETILEN, Belge.Tur.EK1_IMZALI
KABUL, DEFTER = Belge.Tur.KABUL_BELGESI, Belge.Tur.DEFTER


@pytest.mark.parametrize(
    ("durum", "belgeler", "adim", "baslik", "eylem", "belge_turu"),
    [
        (D.TASLAK, (), 1, "Önce EK-1 formunu doldur", "baglanti", None),
        (D.TASLAK, (URETILEN,), 1, "EK-1'ini imzalat ve yükle", "yukle", IMZALI),
        (D.TASLAK, (URETILEN, IMZALI), 1, "Başvurunu gönder", "gonder", None),
        (D.INCELEMEDE, (URETILEN, IMZALI), 2, "Sıra komisyonda.", None, None),
        (D.ONAYLANDI, (URETILEN, IMZALI), 4, "Başvurun onaylandı.", None, None),
        (D.BUROYA_GONDERILDI, (URETILEN, IMZALI), 5, "Sırada kabul belgen var", "yukle", KABUL),
        (D.KABUL_BELGESI_YUKLENDI, (KABUL,), 5, "Stajına az kaldı.", None, None),
        (D.STAJDA, (KABUL,), 5, None, "yukle", DEFTER),
        (D.DEFTER_YUKLENDI, (DEFTER,), 6, "Sıra komisyonda.", None, None),
        (D.DEFTER_DUZELTME, (DEFTER,), 6, "Komisyon defterinde düzeltme istedi", "yukle", DEFTER),
        (D.ON_KONTROLDE, (URETILEN, IMZALI), 2, "Sıra ön kontrolde.", None, None),
        (D.AKTARILDI, (DEFTER,), 7, "Stajın tamamlandı", None, None),
        (D.SICIL_YUKLENDI, (DEFTER,), 7, "Sıra sicil fişinde.", None, None),
        (D.TAMAMLANDI, (DEFTER,), 7, "Stajın tamamlandı", None, None),
    ],
)
def test_her_durumda_dogru_adim_baslik_ve_eylem(
    client: Client, ogrenci: Kullanici, durum, belgeler, adim, baslik, eylem, belge_turu
) -> None:
    basvuru = _basvuru(ogrenci, durum, *belgeler)
    if durum == D.TASLAK and belgeler:
        _ek1(basvuru)
    masa = ogrenci_masasi(basvuru)
    assert masa["adim"] == adim
    if baslik:
        assert masa["baslik"] == baslik
    assert (masa["eylem"] or {}).get("tur") == eylem
    assert (masa["eylem"] or {}).get("belge_turu") == belge_turu
    client.force_login(ogrenci)
    sayfa = client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).content.decode()
    assert f'data-adim="{adim}"' in _om(sayfa)
    assert _om(sayfa).count('class="om-adim bitti"') == masa["ilerleme"]["biten"]
    assert durum not in re.search(r'<section class="masa om.*?</section>', sayfa, re.S).group(0)
    # Öğrencinin işi yoksa birincil düğme yok.
    assert ('class="om-dugme' in sayfa) == bool(eylem)


def _duzeltmeye_al(basvuru: Basvuru, komisyon: Kullanici, not_metni: str) -> None:
    """Komisyon ekranındaki gibi: INCELEMEDE'den hoca kontrolü ve gerçek geçişle."""
    kontrol = HocaKontrolu(
        basvuru=basvuru, inceleme_id=basvuru.guncel_inceleme_id(), yapan=komisyon,
        **dict.fromkeys(HocaKontrolu.MADDELER, HocaKontrolu.Secim.UYGUN),
    )
    kontrol.duzeltme_notu = not_metni
    kontrol.save()
    basvuru.duzeltme_iste(komisyon, not_metni=not_metni)
    basvuru.save(update_fields=["durum"])


def _om(sayfa: str) -> str:
    return re.search(r'<section class="masa om.*?</section>', sayfa, re.S).group(0)


def test_duzeltme_notu_tam_gorunur_ve_yapiskan_not(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    basvuru = _basvuru(ogrenci, D.INCELEMEDE, URETILEN, IMZALI)
    _ek1(basvuru)
    not_metni = "Firma kaşesi okunmuyor <script>x</script>\n\nUygun bulunmayan:\n• 19. Kaşe var"
    _duzeltmeye_al(basvuru, komisyon, not_metni)
    client.force_login(ogrenci)
    sayfa = client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).content.decode()
    om = _om(sayfa)
    assert "Komisyon bir <em>düzeltme</em> istedi" in om
    notu = re.search(r'<div class="om-not">.*?</div>', om, re.S).group(0)
    assert "Firma kaşesi okunmuyor &lt;script&gt;" in notu and "• 19. Kaşe var" in notu
    assert "<script>x" not in om
    veri = json.loads(re.search(r'id="om-veri" type="application/json">(.*?)<', sayfa).group(1))
    assert veri["yapiskan"] is True
    # K-39: form değişmediyse eski imzalı nüsha geçerli; yeniden gönderilebilir.
    assert 'value="EK1_IMZALI"' not in om and "Yeniden gönder" in om and "Formu düzelt" in om
    # Sunucunun kabul ettiği gönderim yolu (W-30 öncesindeki panel) arayüzde kalır.
    assert f'action="{reverse("basvuru_gonder", args=[basvuru.pk])}"' in sayfa
    # Oluşturulan EK-1 sayfada indirilebilir kalır.
    uretilen = basvuru.belgeler.get(tur=URETILEN)
    assert reverse("belge_indir", args=[uretilen.pk]) in sayfa


def test_duzeltmede_yeni_imzali_nusha_sonraki_kayitlarla_unutulmaz(
    ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    basvuru = _basvuru(ogrenci, D.INCELEMEDE, URETILEN, IMZALI)
    _ek1(basvuru)
    _duzeltmeye_al(basvuru, komisyon, "Kaşe yok.")
    # K-39: form alanı değişince imzalı nüsha düşer ve yenisi istenir.
    basvuru.belgeler.filter(tur=IMZALI).update(etkin=False)
    assert ogrenci_masasi(basvuru)["eylem"]["tur"] == "yukle"
    _basvuru_belgesi(basvuru, IMZALI)
    assert ogrenci_masasi(basvuru)["eylem"]["tur"] == "gonder"
    # Bu durumda yapılan başka bir kayıt (ör. staj türü düzenleme) düzeltme anını kaydırmaz.
    basvuru.save()
    assert ogrenci_masasi(basvuru)["eylem"]["tur"] == "gonder"


def _basvuru_belgesi(basvuru: Basvuru, tur: str) -> None:
    Belge.objects.create(
        basvuru=basvuru, tur=tur, dosya=f"{tur}-yeni.pdf", ozgun_ad=f"{tur}-yeni.pdf", boyut=1,
        sha256="1" * 64, yukleyen=basvuru.ogrenci,
    )


def test_model_akisinda_baslik_eylemle_uyumlu(
    settings, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    settings.ON_KONTROL_MODEL = True
    PDF, EXCEL = Belge.Tur.EK1_PDF, Belge.Tur.EK1_EXCEL
    masa = ogrenci_masasi(_basvuru(ogrenci, D.TASLAK))
    assert masa["baslik"] == "EK-1 dosyalarını yükle" and masa["eylem"]["tur"] == "baglanti"
    masa = ogrenci_masasi(_basvuru(ogrenci, D.TASLAK, PDF, EXCEL))
    assert masa["baslik"] == "Başvurunu gönder" and masa["eylem"]["tur"] == "gonder"
    # Düzeltmede değişiklik yapılmadan yeniden gönderme önerilmez.
    basvuru = _basvuru(ogrenci, D.INCELEMEDE, PDF, EXCEL)
    _duzeltmeye_al(basvuru, komisyon, "Excel eksik.")
    assert ogrenci_masasi(basvuru)["eylem"]["adres"] == "#belge-yukle"
    basvuru.belgeler.filter(tur=PDF).update(etkin=False)
    _basvuru_belgesi(basvuru, PDF)
    assert ogrenci_masasi(basvuru)["eylem"]["tur"] == "gonder"


def test_birincil_dugme_mevcut_yukleme_formuna_bagli(client: Client, ogrenci: Kullanici) -> None:
    basvuru = _basvuru(ogrenci, D.BUROYA_GONDERILDI, URETILEN, IMZALI)
    client.force_login(ogrenci)
    sayfa = client.get(reverse("basvurularim")).content.decode()
    form = re.search(r'<form [^>]*data-yukle.*?</form>', sayfa, re.S).group(0)
    assert f'action="{reverse("belge_yukle", args=[basvuru.pk])}"' in form
    assert 'enctype="multipart/form-data"' in form and 'method="post"' in form
    assert '<input type="hidden" name="tur" value="KABUL_BELGESI">' in form
    assert 'name="dosya"' in form and "required" in form and 'type="submit"' in form
    # İstemci uyarısı sunucu sınırlarıyla aynı değerleri kullanır.
    uzanti, _, sinir_mb = _DOSYA_KURALLARI[KABUL]
    assert f'data-uzanti="{uzanti}"' in form and f'data-sinir-mb="{sinir_mb}"' in form
    # JS olmadan da normal form gönderimi çalışır; sunucu hatası masadaki formda görünür.
    yanit = client.post(form_adresi := reverse("belge_yukle", args=[basvuru.pk]), {
        "tur": KABUL, "dosya": _dosya("kabul.docx", b"%PDF-1.4"),
    })
    assert yanit.status_code == 400 and ".pdf uzantılı dosya" in yanit.content.decode()
    Basvuru.objects.filter(pk=basvuru.pk).update(
        baslangic_tarihi=timezone.localdate() + timedelta(days=30)
    )
    yanit = client.post(form_adresi, {"tur": KABUL, "dosya": _dosya("kabul.pdf", b"%PDF-1.4")})
    assert yanit.status_code == 302
    basvuru.refresh_from_db()
    assert basvuru.durum == D.KABUL_BELGESI_YUKLENDI


def _dosya(ad: str, veri: bytes):
    from django.core.files.uploadedfile import SimpleUploadedFile

    return SimpleUploadedFile(ad, veri)


def test_ogrenci_yalniz_kendi_dosyasini_gorur(client: Client, ogrenci: Kullanici) -> None:
    basvuru = _basvuru(ogrenci, D.INCELEMEDE)
    baska = Kullanici.objects.create_user("baska@ornek.test", ogrenci_no="202313709099")
    _basvuru(baska, D.STAJDA)
    client.force_login(baska)
    assert client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).status_code == 404
    yanit = client.post(reverse("belge_yukle", args=[basvuru.pk]), {
        "tur": DEFTER, "dosya": _dosya("defter.pdf", b"%PDF-1.4"),
    })
    assert yanit.status_code == 404 and not basvuru.belgeler.exists()
    liste = client.get(reverse("basvurularim")).content.decode()
    assert basvuru.evrak_no not in liste and "Defteri yükle" in liste
    # İkinci başvuru üst menüden açılır; başkasının dosyasına bağlantı yok.
    assert f'href="{reverse("basvuru_yeni")}"' in liste
    assert f'href="{reverse("basvuru_ayrinti", args=[basvuru.pk])}"' not in liste


def test_kagitlarda_kimlik_telefon_ve_universite_yok(client: Client, ogrenci: Kullanici) -> None:
    basvuru = _basvuru(ogrenci, D.INCELEMEDE, URETILEN, IMZALI)
    _ek1(basvuru)
    client.force_login(ogrenci)
    sayfa = client.get(reverse("basvuru_ayrinti", args=[basvuru.pk])).content.decode()
    veri = re.search(r'id="om-veri" type="application/json">(.*?)</script>', sayfa).group(1)
    assert json.loads(veri)["kagitlar"] == ["ek1", "imzali"]
    for gizli in ("10000000146", "0532 123 45 67", "0266 111 22 33", "0266 444 55 66"):
        assert gizli not in veri
    js = (UYGULAMA / "static" / "basvurular" / "masa_sahne.js").read_text(encoding="utf-8")
    js = re.sub(r"//.*", "", js)  # yorumlar kural açıklıyor; kâğıda çizilen metinler denetlenir
    for yok in ("Üniversite", "ÜNİVERSİTE", "Balıkesir", "BALIKESİR", "Fakülte", "T.C."):
        assert yok not in veri and yok not in js


def test_uydurma_sure_ifadesi_yok() -> None:
    kaynaklar = [
        UYGULAMA / "ogrenci_masa.py",
        UYGULAMA / "templatetags" / "arayuz.py",
        UYGULAMA / "templates" / "basvurular" / "_ogrenci_masa.html",
        UYGULAMA / "templates" / "basvurular" / "_yol.html",
        UYGULAMA / "static" / "basvurular" / "ogrenci_masa.js",
    ]
    yasak = re.compile(
        r"son gün|son teslim|genellikle|iş günü sürer|gün içinde|saat içinde|dakika içinde"
        r"|\d+\s*(iş\s*)?gün(ü)? (sürer|içinde)|hafta içinde",
        re.I,
    )
    for yol in kaynaklar:
        metin = yol.read_text(encoding="utf-8")
        assert not yasak.search(metin), (yol.name, yasak.search(metin))


def test_baslikta_vurgu_ve_kacis() -> None:
    from basvurular.templatetags.arayuz import vurgula

    assert vurgula("Sıra komisyonda.", "komisyonda.") == "Sıra <em>komisyonda.</em>"
    assert vurgula("<b> düzeltme", "düzeltme") == "&lt;b&gt; <em>düzeltme</em>"
    assert vurgula("Stajın tamamlandı", "yok") == "Stajın tamamlandı"
    assert vurgula("Önce EK-1 formunu doldur", "doldur") == (
        'Önce <span class="bitisik">EK-1</span> formunu <em>doldur</em>'
    )
    assert vurgula("Önce EK-1", "EK-1") == 'Önce <em><span class="bitisik">EK-1</span></em>'


def test_tarih_satiri_kayitli_tarihlerden(ogrenci: Kullanici, monkeypatch) -> None:
    from basvurular import ogrenci_masa

    basvuru = _basvuru(ogrenci, D.KABUL_BELGESI_YUKLENDI)  # 03.08–28.08.2026
    for bugun, beklenen in (
        (date(2026, 7, 24), "Başlangıç 3 Ağustos · 10 gün kaldı"),
        (date(2026, 8, 18), "Bitiş 28 Ağustos · 10 gün kaldı"),
        (date(2026, 9, 1), ""),
    ):
        monkeypatch.setattr(ogrenci_masa.timezone, "localdate", lambda b=bugun: b)
        assert ogrenci_masa._tarih_satiri(basvuru) == beklenen
    basvuru.baslangic_tarihi = None
    assert ogrenci_masa._tarih_satiri(basvuru) == ""
