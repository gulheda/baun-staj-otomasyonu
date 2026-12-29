import json
import re
from datetime import date, timedelta
from pathlib import Path

import pytest
from basvurular.models import Basvuru, Ek1Formu, Kullanici
from django.test import Client
from django.urls import reverse
from django.utils import timezone

UYGULAMA = Path(__file__).resolve().parents[2] / "web" / "basvurular"
STATIK = UYGULAMA / "static" / "basvurular"

pytestmark = pytest.mark.django_db


def _basvuru(ogrenci: Kullanici, durum: str, gonderim_gun_once: int = 0, **ek) -> Basvuru:
    return Basvuru.objects.create(
        ogrenci=ogrenci,
        staj_turu=Basvuru.StajTuru.ZORUNLU_1,
        durum=durum,
        aydinlatma_okuma_zamani=timezone.now() - timedelta(days=gonderim_gun_once),
        **ek,
    )


def test_ana_masaya_yalniz_komisyon_uyesi_girer(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    adres = reverse("ana_masa")
    assert client.get(adres).status_code == 302  # girişe yönlenir
    client.force_login(ogrenci)
    assert client.get(adres).status_code == 403
    yonetici = Kullanici.objects.create_user("yonetici@ornek.test", rol=Kullanici.Rol.YONETICI)
    client.force_login(yonetici)
    assert client.get(adres).status_code == 403
    client.force_login(komisyon)
    assert client.get(adres).status_code == 200
    assert client.get(reverse("anasayfa")).url == adres


def test_bekleyen_sayisi_ve_rakamlar_gercek_sorgulardan(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    bugun = timezone.localdate()
    eski = _basvuru(ogrenci, Basvuru.Durum.INCELEMEDE, gonderim_gun_once=5)
    _basvuru(ogrenci, Basvuru.Durum.INCELEMEDE, gonderim_gun_once=1)
    _basvuru(ogrenci, Basvuru.Durum.INCELEMEDE, gonderim_gun_once=3)
    for durum in (Basvuru.Durum.TASLAK, Basvuru.Durum.ON_KONTROLDE, Basvuru.Durum.ONAYLANDI):
        _basvuru(ogrenci, durum)
    # Stajda: bitişi gelmemiş (2) ya da tarihsiz (1); bitişi geçmiş olandan defter beklenir.
    for bitis in (bugun, bugun + timedelta(days=9)):
        _basvuru(ogrenci, Basvuru.Durum.STAJDA, bitis_tarihi=bitis)
    _basvuru(ogrenci, Basvuru.Durum.STAJDA)
    _basvuru(ogrenci, Basvuru.Durum.STAJDA, bitis_tarihi=bugun - timedelta(days=1))
    _basvuru(ogrenci, Basvuru.Durum.DEFTER_DUZELTME)
    for durum in (Basvuru.Durum.TAMAMLANDI, Basvuru.Durum.AKTARILDI, Basvuru.Durum.TAMAMLANDI):
        _basvuru(ogrenci, durum)

    client.force_login(komisyon)
    yanit = client.get(reverse("ana_masa"))
    assert yanit.context["bekleyen_sayisi"] == 3
    assert yanit.context["ilk"] == eski
    assert yanit.context["rakamlar"] == {"stajda": 3, "defter": 2, "tamam": 3}
    sayfa = yanit.content.decode()
    assert '<em class="masa-sayi">3 başvuru</em><br>seni bekliyor.' in sayfa
    for sayi, etiket in ((3, "Stajda"), (2, "Defter bekleniyor"), (3, "Tamamlandı")):
        assert f"<b>{sayi}</b><span>{etiket}</span></a></li>" in sayfa
    assert 'data-kagit="3"' in sayfa


def test_kagit_sayisi_en_cok_sekiz(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    for gun in range(11):
        _basvuru(ogrenci, Basvuru.Durum.INCELEMEDE, gonderim_gun_once=gun)
    client.force_login(komisyon)
    sayfa = client.get(reverse("ana_masa")).content.decode()
    assert '<em class="masa-sayi">11 başvuru</em>' in sayfa and 'data-kagit="8"' in sayfa


def test_bekleyen_yoksa_sakin_cumle_ve_basvurular_baglantisi(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    _basvuru(ogrenci, Basvuru.Durum.ONAYLANDI)
    client.force_login(komisyon)
    yanit = client.get(reverse("ana_masa"))
    sayfa = yanit.content.decode()
    assert yanit.context["bekleyen_sayisi"] == 0
    assert "<h1>Bekleyen başvuru yok<em>.</em></h1>" in sayfa and "seni bekliyor" not in sayfa
    assert f'<a class="masa-dugme" href="{reverse("komisyon")}">' in sayfa
    assert 'data-kagit="0"' in sayfa and "masa-basla" not in sayfa


def test_js_kapaliyken_dugme_en_eski_bekleyene_giden_baglanti(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    _basvuru(ogrenci, Basvuru.Durum.INCELEMEDE, gonderim_gun_once=2)
    eski = _basvuru(ogrenci, Basvuru.Durum.INCELEMEDE, gonderim_gun_once=8)
    client.force_login(komisyon)
    sayfa = client.get(reverse("ana_masa")).content.decode()
    adres = reverse("komisyon_basvuru_ayrinti", args=[eski.pk])
    assert f'<a class="masa-dugme" id="masa-basla" href="{adres}">İncelemeye başla' in sayfa
    # Sahne JS olmadan gizli kalır; statik görüntü sunucu HTML'inde.
    assert re.search(r"<canvas [^>]*\bhidden>", sayfa)
    assert '<div class="masa-statik"' in sayfa
    assert (STATIK / "masa" / "statik.webp").stat().st_size > 10_000


def test_ust_kagitta_kimlik_ve_telefon_yok(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    basvuru = _basvuru(ogrenci, Basvuru.Durum.INCELEMEDE, firma_adi="Kuzey Yazılım")
    Ek1Formu.objects.create(
        basvuru=basvuru,
        ogrenci_no="202313709045",
        ad_soyad="Ayşe Yılmaz",
        tc_kimlik="10000000146",
        telefon="0532 123 45 67",
        firma_adi="Kuzey Yazılım",
        firma_telefonu="0266 111 22 33",
        yetkili_telefon="0266 444 55 66",
        calisan_sayisi=5,
        muhendis_sayisi=2,
        baslangic=date(2026, 8, 3),
        bitis=date(2026, 8, 28),
    )
    client.force_login(komisyon)
    sayfa = client.get(reverse("ana_masa")).content.decode()
    veri = re.search(r'<script id="masa-kagit" type="application/json">(.*?)</script>', sayfa)
    kagit = json.loads(veri.group(1))
    assert kagit["ad"] == "Ayşe Yılmaz" and kagit["bas"] == "03.08.2026"
    for gizli in ("10000000146", "0532 123 45 67", "0266 111 22 33", "0266 444 55 66"):
        assert gizli not in sayfa


def test_three_yerelde_lisansli_ve_yalniz_ana_masada(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    kutuphane = STATIK / "vendor" / "three-r170.iife.min.js"
    assert kutuphane.stat().st_size > 100_000
    assert "MIT License" in (STATIK / "vendor" / "LICENSE").read_text(encoding="utf-8")
    # Kütüphanedeki tek adres XHTML ad alanı; ağdan bir şey yüklemez.
    assert set(re.findall(r"https?://[^\s\"'`)]+", kutuphane.read_text(encoding="utf-8"))) <= {
        "http://www.w3.org/1999/xhtml"
    }
    basvuru = _basvuru(ogrenci, Basvuru.Durum.INCELEMEDE)
    client.force_login(komisyon)
    masa = client.get(reverse("ana_masa")).content.decode()
    betikler = re.findall(r'<script src="([^"]+)"', masa)
    assert "/static/basvurular/vendor/three-r170.iife.min.js" in betikler
    assert "/static/basvurular/ana_masa.js" in betikler
    assert all(b.startswith("/static/") for b in betikler)
    for adres in (
        reverse("komisyon"),
        reverse("komisyon_basvuru_ayrinti", args=[basvuru.pk]),
        reverse("aktar_secim"),
    ):
        assert "three" not in client.get(adres).content.decode(), adres
    # W-19: öğrenci listesi ve ayrıntısı da ortak sahneyi yükler; diğer sayfaları yüklemez.
    client.force_login(ogrenci)
    for adres in (reverse("basvurularim"), reverse("basvuru_ayrinti", args=[basvuru.pk])):
        betikler = re.findall(r'<script src="([^"]+)"', client.get(adres).content.decode())
        assert "/static/basvurular/vendor/three-r170.iife.min.js" in betikler, adres
        assert "/static/basvurular/masa_sahne.js" in betikler, adres
        assert all(b.startswith("/static/") for b in betikler), adres
    for adres in (reverse("basvuru_yeni"), reverse("aydinlatma_metni"), reverse("soru_sor")):
        assert "three" not in client.get(adres).content.decode(), adres


def test_inceleme_sayaci_ve_onceki_sonraki(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    ikinci = _basvuru(ogrenci, Basvuru.Durum.INCELEMEDE, gonderim_gun_once=4)
    birinci = _basvuru(ogrenci, Basvuru.Durum.INCELEMEDE, gonderim_gun_once=9)
    ucuncu = _basvuru(ogrenci, Basvuru.Durum.INCELEMEDE, gonderim_gun_once=1)
    onayli = _basvuru(ogrenci, Basvuru.Durum.ONAYLANDI, gonderim_gun_once=20)
    client.force_login(komisyon)

    def ayrinti(b: Basvuru) -> str:
        return reverse("komisyon_basvuru_ayrinti", args=[b.pk])

    sayfa = client.get(ayrinti(ikinci)).content.decode()
    assert '<span class="sayac-sira" aria-current="page">2 / 3</span>' in sayfa
    assert f'href="{ayrinti(birinci)}" rel="prev"' in sayfa
    assert f'href="{ayrinti(ucuncu)}" rel="next"' in sayfa
    assert f'<a class="ikon" href="{reverse("ana_masa")}" aria-label="Ana masaya dön">' in sayfa

    ilk = client.get(ayrinti(birinci)).content.decode()
    assert "1 / 3</span>" in ilk and 'rel="prev"' not in ilk and 'rel="next"' in ilk
    son = client.get(ayrinti(ucuncu)).content.decode()
    assert "3 / 3</span>" in son and 'rel="next"' not in son and 'rel="prev"' in son
    # Bekleyenler arasında olmayan başvuruda sayaç yok.
    assert "sayac-sira" not in client.get(ayrinti(onayli)).content.decode()


def test_defter_satiri_ve_bos_masada_deftere_yonlendirme(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    client.force_login(komisyon)
    defterler = f'{reverse("komisyon")}?durum={Basvuru.Durum.DEFTER_YUKLENDI}'
    sayfa = client.get(reverse("ana_masa")).content.decode()
    assert "defter okunmayı bekliyor" not in sayfa
    assert "masa-statik masa-statik-bos" in sayfa

    for _ in range(2):
        _basvuru(ogrenci, Basvuru.Durum.DEFTER_YUKLENDI)
    sayfa = client.get(reverse("ana_masa")).content.decode()
    assert "<h1>Bekleyen başvuru yok<em>.</em></h1>" in sayfa
    assert f'<a href="{defterler}">2 defter okunmayı bekliyor</a>' in sayfa
    assert f'<a class="masa-dugme" href="{defterler}">Defterlere geç' in sayfa

    _basvuru(ogrenci, Basvuru.Durum.INCELEMEDE)
    yanit = client.get(reverse("ana_masa"))
    sayfa = yanit.content.decode()
    assert yanit.context["bekleyen_sayisi"] == 1  # defterler N'ye girmez
    assert f'<a href="{defterler}">2 defter de okunmayı bekliyor.</a>' in sayfa
    assert 'id="masa-basla"' in sayfa and "masa-statik-bos" not in sayfa
    # Sayaç defter listesini açar; listedeki her defter satırında doğrudan inceleme bağlantısı.
    assert f'<a href="{defterler}"><b>2</b><span>Defter okunacak</span></a>' in sayfa
    liste = client.get(defterler).content.decode()
    assert liste.count('class="satir-eylem"') == 2
    defter = Basvuru.objects.filter(durum=Basvuru.Durum.DEFTER_YUKLENDI).first()
    assert f'href="{reverse("defter_incele", args=[defter.pk])}">Defteri incele</a>' in liste
    # Defteri inceleyemeyen rol (yönetici) bağlantıyı görmez.
    yonetici = Kullanici.objects.create_user("yonetici@ornek.test", rol=Kullanici.Rol.YONETICI)
    client.force_login(yonetici)
    assert "Defteri incele" not in client.get(defterler).content.decode()


def test_karar_sonrasi_sirada_bekleyen_ve_yonetici_etiketi(
    client: Client, ogrenci: Kullanici, komisyon: Kullanici
) -> None:
    karar = _basvuru(ogrenci, Basvuru.Durum.ONAYLANDI)
    bekleyen = _basvuru(ogrenci, Basvuru.Durum.INCELEMEDE)
    client.force_login(komisyon)
    sayfa = client.get(reverse("komisyon_basvuru_ayrinti", args=[karar.pk])).content.decode()
    adres = reverse("komisyon_basvuru_ayrinti", args=[bekleyen.pk])
    assert f'<a class="inc-sonraki" href="{adres}">Sıradaki bekleyen başvuru' in sayfa
    assert 'aria-label="Süreç adımları"' in sayfa
    assert 'aria-label="İncelemeni bekleyen başvurular"' in client.get(adres).content.decode()

    yonetici = Kullanici.objects.create_user("yonetici@ornek.test", rol=Kullanici.Rol.YONETICI)
    client.force_login(yonetici)
    sayfa = client.get(adres).content.decode()
    assert 'aria-label="İncelemede bekleyen başvurular"' in sayfa
    assert "İncelemeni" not in sayfa
