"""Canlı uygulamada uçtan uca akış: öğrenci başvurur, komisyon düzeltme ister, öğrenci düzeltir,
komisyon onaylar; büro, defter, tamamlama, aktarım, soru, aydınlatma, çıkış/giriş ve (W-40)
üye olma ile şifre sıfırlama.

Önce (sırayla):
1. Taze veritabanı: `manage.py migrate`, sonra `manage.py ornek_veri --tanitim`. EK-1/EK-2
   PDF'leri için LibreOffice (`soffice`) ya da Microsoft Word gerekir; Word ile birkaç dakika
   sürer. Komut sonunda yazdığı komisyon şifresini not edin (KOMISYON_SIFRE).
2. `manage.py bot_dizinle`: dizin yoksa soru botu "Bilgi dizini şu an kullanılamıyor" der.
3. Sunucu `DEBUG=1 DEMO_GIRIS=1 manage.py runserver`; yanında `manage.py denetim_iscisi`
   (EK-1 üretimi, ön kontrol ve e-posta kuyruğu).

KOMISYON_SIFRE=... [EPOSTA_KLASORU=web/epostalar] env -u VIRTUAL_ENV uv run --with playwright \
    python scripts/canli_akis.py http://127.0.0.1:8000 [görüntü klasörü]

EPOSTA_KLASORU verilirse (DEBUG'da e-postalar oraya dosya olarak düşer) üyelik bağlantısı
açılıp hesap etkinleştirilir; verilmezse yalnız üye olma ve sıfırlama istekleri denenir.

Her adımda 4xx/5xx yanıt, konsol hatası, yatay taşma ve beklenen eylemin yokluğu sayılır;
sonunda "0 hata" yazmazsa 1 döner. Tanıtım verisindeki 21 numaralı öğrenci (tamamlanmış
stajı olan) yeni başvuru açar; aynı veritabanında ikinci kez çalıştırmak için veriyi yenileyin.
"""

import os
import quopri
import re
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Browser, Page, expect, sync_playwright

from staj_denetim.sentetik.varyantlar import varyantlar

OGRENCI_NO = "202313709921"
KOMISYON = os.environ.get("KOMISYON_EPOSTA", "komisyon@ornek.test")
BEKLEME = 90_000  # iş kuyruğu (EK-1 üretimi, ön kontrol) için ms


def _tc() -> str:
    d = [1, 0, 0, 0, 0, 0, 0, 0, 1]
    d.append((7 * sum(d[0:9:2]) - sum(d[1:8:2])) % 10)
    d.append(sum(d) % 10)
    return "".join(map(str, d))


def _tarihler() -> tuple[date, date]:
    """Tanıtım verisiyle aynı, yayımlanmış takvimde geçerli 20 iş günlük yaz stajı aralığı."""
    return varyantlar[0].tarihler


class Akis:
    def __init__(self, kok: str, tarayici: Browser, goruntu: Path | None) -> None:
        self.kok, self.tarayici, self.goruntu = kok.rstrip("/"), tarayici, goruntu
        self.hatalar: list[str] = []
        self.adim = ""
        self.sayfalar: list[Page] = []

    def oturum(self, genislik: int = 1440) -> Page:
        baglam = self.tarayici.new_context(viewport={"width": genislik, "height": 900})
        baglam.on("response", lambda y: y.status >= 400 and self._hata(f"{y.status} {y.url}"))
        baglam.set_default_timeout(15_000)
        sayfa = baglam.new_page()
        sayfa.on("console", lambda m: m.type == "error" and self._hata(f"konsol: {m.text}"))
        sayfa.on("pageerror", lambda e: self._hata(f"sayfa hatası: {e}"))
        self.sayfalar.append(sayfa)
        return sayfa

    def _hata(self, metin: str) -> None:
        self.hatalar.append(f"[{self.adim}] {metin}")

    def _tasma(self) -> None:
        for sayfa in self.sayfalar:
            olcu = "document.documentElement.scrollWidth > document.documentElement.clientWidth"
            if sayfa.url.startswith("http") and sayfa.evaluate(olcu):
                self._hata(f"yatay taşma {sayfa.url}")

    def git(self, sayfa: Page, yol: str) -> None:
        sayfa.goto(self.kok + yol)

    def cek(self, sayfa: Page, ad: str) -> None:
        if self.goruntu:
            sayfa.wait_for_timeout(600)
            sayfa.screenshot(path=str(self.goruntu / f"W-31-akis-{ad}.png"), full_page=True)

    def adimla(self, ad: str, is_) -> None:  # noqa: ANN001
        self.adim = ad
        try:
            is_()
            self._tasma()
            print(f"✓ {ad}")
        except Exception as hata:  # noqa: BLE001 — adım düşerse sonraki adımlar yine denenir
            self._hata(f"adım tamamlanamadı: {str(hata).splitlines()[0]}")
            for i, sayfa in enumerate(self.sayfalar):
                self.cek(sayfa, f"hata-{len(self.hatalar)}-{i}")
            print(f"✗ {ad}: {str(hata).splitlines()[0]}")


def ogrenci_girisi(akis: Akis, sayfa: Page) -> None:
    akis.git(sayfa, "/giris/")
    sayfa.fill('[name="ogrenci_no"]', OGRENCI_NO)
    sayfa.locator('form[action="/giris/tanitim/"] button').click()
    expect(sayfa).to_have_url(re.compile(r"/basvurularim/$"))


def komisyon_girisi(akis: Akis, sayfa: Page) -> None:
    akis.git(sayfa, "/giris/")
    sayfa.fill('[name="username"]', KOMISYON)
    sayfa.fill('[name="password"]', os.environ["KOMISYON_SIFRE"])
    sayfa.locator('form[action="/giris/"] button').click()
    expect(sayfa).to_have_url(re.compile(r"/komisyon/masa/$"))


def ek1_doldur(sayfa: Page, bas: date, bit: date) -> None:
    alanlar = {
        "ad_soyad": "Deniz Akış", "tc_kimlik": _tc(), "uyruk": "T.C.",
        "telefon": "0532 123 45 67", "firma_adi": "Akış Yazılım", "faaliyet_alani": "Yazılım",
        "firma_telefonu": "0216 555 12 34", "firma_epostasi": "firma@ornek.test",
        "calisan_sayisi": "40", "muhendis_sayisi": "4", "yetkili_ad_soyad": "Ada Yetkili",
        "yetkili_unvan": "Proje Sorumlusu", "yetkili_eposta": "yetkili@ornek.test",
        "yetkili_telefon": "0532 765 43 21",
        "baslangic": bas.isoformat(), "bitis": bit.isoformat(),
    }
    for ad, deger in alanlar.items():
        sayfa.fill(f'[name="{ad}"]', deger)
    kutu = sayfa.locator('input[name="muhendis_alanlari"]').first
    if not kutu.is_checked():
        kutu.check()
    for ad in ("yurt_disi", "cumartesi", "ucret"):
        sayfa.locator(f'input[name="{ad}"][value="H"]').check()


def sec_ve_yukle(sayfa: Page, dosya: Path) -> None:
    """Masadaki tek mavi düğme: dosya seçilir, "Gönder" ile yüklenir."""
    with sayfa.expect_file_chooser() as secici:
        sayfa.locator(".om-sec").click()
    secici.value.set_files(str(dosya))
    sayfa.locator(".om-gonder-dugmesi").click()
    sayfa.wait_for_load_state()


def bekle_baslik(akis: Akis, sayfa: Page, metin: str) -> None:
    """İş kuyruğu bitene dek (sayfa kendini yeniler) masa başlığını bekler."""
    expect(sayfa.locator("#om-baslik")).to_contain_text(metin, timeout=BEKLEME)


def calistir(kok: str, goruntu: Path | None) -> list[str]:
    gecici = Path(tempfile.mkdtemp(prefix="canli-akis-"))
    bas, bit = _tarihler()
    with sync_playwright() as p:
        tarayici = p.chromium.launch(channel="chrome")
        akis = Akis(kok, tarayici, goruntu)
        ogr, kom = akis.oturum(), akis.oturum()
        ozel = {}

        def yeni_basvuru() -> None:
            ogrenci_girisi(akis, ogr)
            ogr.get_by_role("link", name="Yeni başvuru").first.click()
            ogr.get_by_role("button", name=re.compile("Devam|Başvuru|Oluştur|Kaydet")).last.click()
            expect(ogr).to_have_url(re.compile(r"/basvurular/(\d+)/ek1/$"))
            ozel["id"] = re.search(r"/basvurular/(\d+)/", ogr.url)[1]
            akis.cek(ogr, "1-ek1-bos")

        def hatali_giris() -> None:
            ek1_doldur(ogr, bas, bas - timedelta(days=3))
            ogr.get_by_role("button", name="Kontrol et").click()
            expect(ogr.locator(".hatali, .errorlist, [role=alert]").first).to_be_visible()
            akis.cek(ogr, "2-ek1-hata")

        def ek1_olustur() -> None:
            ek1_doldur(ogr, bas, bit)
            ogr.get_by_role("button", name="Kontrol et").click()
            ogr.get_by_role("button", name="EK-1'i oluştur").click()
            akis.git(ogr, f"/basvurular/{ozel['id']}/")
            bekle_baslik(akis, ogr, "imza")
            # Sistemin ürettiği EK-1 indirilir; imzalı nüsha yerine sentetik olarak yüklenir.
            with ogr.expect_download() as indirme:
                ogr.get_by_role("link", name="EK-1'i indir").click()
            ozel["pdf"] = gecici / "ek1-imzali.pdf"
            indirme.value.save_as(ozel["pdf"])
            akis.cek(ogr, "3-imza-bekliyor")

        def yukle_gonder() -> None:
            sec_ve_yukle(ogr, ozel["pdf"])
            ogr.locator('input[name="aydinlatma_okundu"]').check()
            ogr.get_by_role("button", name="Başvuruyu gönder").click()
            bekle_baslik(akis, ogr, "komisyon")
            akis.cek(ogr, "4-gonderildi")

        def duzeltme_iste() -> None:
            komisyon_girisi(akis, kom)
            akis.git(kom, f"/komisyon/basvuru/{ozel['id']}/")
            kom.get_by_role("button", name="Hepsi uygun").click()
            kom.locator(".madde-satir").first.locator(".secim-hayir").click()
            kom.fill('[name="duzeltme_notu"]', "Firma kaşesi okunmuyor, yeniden yükleyin.")
            akis.cek(kom, "5-komisyon-duzeltme")
            kom.get_by_role("button", name="Düzeltme iste").click()
            expect(kom.locator(".ogr-firma .durum")).to_have_text("Düzeltme bekliyor")

        def duzelt_yeniden_gonder() -> None:
            akis.git(ogr, f"/basvurular/{ozel['id']}/")
            bekle_baslik(akis, ogr, "düzeltme")
            expect(ogr.locator(".om-not")).to_contain_text("Firma kaşesi okunmuyor")
            akis.cek(ogr, "6-ogrenci-duzeltme")
            # K-39 eki: kaşe "uygun değil" işaretlendi; yeni (farklı) imzalı nüsha yüklenir.
            yeni = gecici / "ek1-imzali-yeni.pdf"
            yeni.write_bytes(ozel["pdf"].read_bytes() + b"\n%yeni")
            sec_ve_yukle(ogr, yeni)
            ogr.locator('input[name="aydinlatma_okundu"]').check()
            ogr.get_by_role("button", name="Yeniden gönder").click()
            bekle_baslik(akis, ogr, "komisyon")

        def onayla() -> None:
            akis.git(kom, f"/komisyon/basvuru/{ozel['id']}/")
            expect(kom.locator(".durum").first).to_have_text("İncelemede", timeout=BEKLEME)
            kom.get_by_role("button", name="Hepsi uygun").click()
            kom.get_by_role("button", name="Kontrolü kaydet").click()
            kom.get_by_role("button", name="Onayla").click()
            expect(kom.locator(".durum").first).to_have_text("Onaylandı")
            akis.cek(kom, "7-onaylandi")

        def buro() -> None:
            akis.git(kom, "/komisyon/buro/")
            kom.locator(f'input[name="basvurular"][value="{ozel["id"]}"]').check()
            kom.get_by_role("button", name="Excel oluştur").click()
            # Elle işaretlemeden önce Excel indirilmiş olmalı (sunucu bunu ister).
            with kom.expect_download():
                kom.get_by_role("link", name="Excel indir").first.click()
            kom.get_by_role("button", name="Gönderildi olarak işaretle").first.click()
            akis.git(kom, f"/komisyon/basvuru/{ozel['id']}/")
            expect(kom.locator(".durum").first).to_have_text("Büroya gönderildi")

        def kabul_belgesi() -> None:
            akis.git(ogr, f"/basvurular/{ozel['id']}/")
            expect(ogr.locator("#om-baslik")).to_contain_text("kabul")
            sec_ve_yukle(ogr, ozel["pdf"])
            expect(ogr.locator("#om-baslik")).not_to_contain_text("kabul belgen", timeout=BEKLEME)
            akis.cek(ogr, "8-kabul-yuklendi")

        def defter_tamamla() -> None:
            # Staj başlangıcı ileri tarihli: defter adımları tanıtımdaki "Defter yüklendi"
            # başvurusunda, ana masadaki sayaçtan ve listedeki "Defteri incele"den gidilir.
            akis.git(kom, "/komisyon/masa/")
            kom.locator(".masa-rakamlar a", has_text="Defter okunacak").click()
            kom.get_by_role("link", name="Defteri incele").first.click()
            expect(kom).to_have_url(re.compile(r"/defter/$"))
            akis.cek(kom, "9-defter")
            kom.get_by_role("button", name="Defteri onayla").click()
            kom.get_by_role("button", name="Sicil fişini teslim aldım").click()
            expect(kom.locator(".durum").first).to_have_text("Tamamlandı")

        def aktarim() -> None:
            akis.git(kom, "/komisyon/aktar/")
            kom.locator('input[name="basvurular"]').first.check()
            kom.get_by_role("button", name="Excel oluştur").click()
            with kom.expect_download():
                kom.get_by_role("link", name=re.compile("dosyasını indir")).first.click()
            kom.get_by_role("link", name="listeyi yenile").first.click()
            onceki = kom.get_by_role("button", name="Aktarıldı olarak işaretle").count()
            kom.get_by_role("button", name="Aktarıldı olarak işaretle").first.click()
            expect(kom.get_by_role("button", name="Aktarıldı olarak işaretle")).to_have_count(
                onceki - 1
            )

        def soru_aydinlatma_cikis() -> None:
            akis.git(ogr, "/soru/")
            ogr.fill('[name="soru"]', "Staj defterini ne zaman yüklerim?")
            ogr.locator("form.form button[type=submit]").first.click()
            expect(ogr.locator(".bot-yanit, .yanit, article, .panel").last).to_be_visible()
            akis.git(ogr, "/aydinlatma/")
            expect(ogr.locator("h1")).to_be_visible()
            for sayfa in (ogr, kom):
                if sayfa.locator(".menu-dugmesi").is_visible():
                    sayfa.locator(".menu-dugmesi").click()
                else:
                    sayfa.locator(".kim-harf").click()
                sayfa.get_by_role("button", name="Çıkış yap").click()
                expect(sayfa).to_have_url(re.compile(r"/giris/$"))
            ogrenci_girisi(akis, ogr)

        def uyelik_ve_sifre_sifirlama() -> None:
            yeni = akis.oturum()
            numara = "202313709977"
            eposta, sifre = f"{numara}@ogr.balikesir.edu.tr", "Akis-sifre-2027!"
            akis.git(yeni, "/uye-ol/")
            for ad, deger in {
                "ad_soyad": "Ece Akış", "ogrenci_no": numara, "email": eposta,
                "sifre": sifre, "sifre_tekrar": sifre,
            }.items():
                yeni.fill(f'[name="{ad}"]', deger)
            yeni.locator('input[name="aydinlatma_okundu"]').check()
            yeni.locator("form button[type=submit]").last.click()
            expect(yeni).to_have_url(re.compile(r"/uye-ol/gonderildi/$"))
            if klasor := os.environ.get("EPOSTA_KLASORU"):
                desen = re.compile(r"https?://\S+/uye-ol/dogrula/\S+/")
                for _ in range(60):  # işçi kuyruktaki e-postayı birkaç saniyede gönderir
                    bulunan = [
                        m[0] for d in sorted(Path(klasor).glob("*.log"))
                        # Gövde quoted-printable: uzun bağlantı satır sonunda "=" ile bölünür.
                        if eposta in (metin := quopri.decodestring(d.read_bytes()).decode())
                        for m in [desen.search(metin)] if m
                    ]
                    if bulunan:
                        break
                    yeni.wait_for_timeout(1000)
                else:
                    raise AssertionError("üyelik e-postası gelmedi")
                akis.git(yeni, urlsplit(bulunan[-1]).path)  # SITE_URL başka kök olabilir
                yeni.fill('[name="sifre"]', sifre)
                yeni.locator("form button[type=submit]").last.click()
                expect(yeni).to_have_url(re.compile(r"/basvurularim/$"))
            unutan = akis.oturum()
            akis.git(unutan, "/sifremi-unuttum/")
            unutan.fill('[name="email"]', eposta)
            unutan.locator("form button[type=submit]").last.click()
            expect(unutan).to_have_url(re.compile(r"/sifremi-unuttum/gonderildi/$"))

        def telefon() -> None:
            dar = akis.oturum(390)
            ogrenci_girisi(akis, dar)
            akis.git(dar, f"/basvurular/{ozel['id']}/")
            akis.cek(dar, "10-telefon")
            dar.locator(".menu-dugmesi").click()
            expect(dar.get_by_role("link", name="Yeni başvuru")).to_be_visible()

        for ad, is_ in [
            ("öğrenci yeni başvuru açar", yeni_basvuru),
            ("hatalı girişte hata mesajı", hatali_giris),
            ("EK-1 oluşturulur, indirilir", ek1_olustur),
            ("imzalı nüsha yüklenir, gönderilir", yukle_gonder),
            ("komisyon düzeltme ister", duzeltme_iste),
            ("öğrenci düzeltip yeniden gönderir", duzelt_yeniden_gonder),
            ("komisyon onaylar", onayla),
            ("büro gönderimi", buro),
            ("kabul belgesi yüklenir", kabul_belgesi),
            ("defter incelenir, staj tamamlanır", defter_tamamla),
            ("aktarım", aktarim),
            ("soru, aydınlatma, çıkış/giriş", soru_aydinlatma_cikis),
            ("üye olma ve şifre sıfırlama", uyelik_ve_sifre_sifirlama),
            ("telefon genişliği", telefon),
        ]:
            akis.adimla(ad, is_)
        tarayici.close()
    for dosya in gecici.iterdir():
        dosya.unlink()
    gecici.rmdir()
    return akis.hatalar


if __name__ == "__main__":
    if len(sys.argv) < 2 or "KOMISYON_SIFRE" not in os.environ:
        sys.exit(__doc__)
    hatalar = calistir(sys.argv[1], Path(sys.argv[2]) if len(sys.argv) > 2 else None)
    for hata in hatalar:
        print(hata)
    print(f"{len(hatalar)} hata")
    sys.exit(1 if hatalar else 0)
