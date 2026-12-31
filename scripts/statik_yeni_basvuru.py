"""Statik tanıtımda yeni başvuru uçtan uca: aç, yanlış/eksik gir, düzelt, gönder, sonraki adıma geç.

env -u VIRTUAL_ENV uv run --with playwright \
    python scripts/statik_yeni_basvuru.py <çıktı> [görüntü klasörü]
Başarısızlıkta 1 döner. Görüntü klasörü verilirse her adımın ekran görüntüsü yazılır.
"""

import re
import sys
from datetime import date, timedelta
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import Page, expect, sync_playwright
from statik_tara import Sessiz

from staj_denetim.takvim import is_gunleri


def _doldur(sayfa: Page, baslangic: date, bitis: date) -> None:
    alanlar = {
        "firma_adi": "Deneme Yazılım", "faaliyet_alani": "Yazılım", "calisan_sayisi": "40",
        "muhendis_sayisi": "4", "yetkili_ad_soyad": "Ada Örnek",
        "baslangic": baslangic.isoformat(), "bitis": bitis.isoformat(),
    }
    for ad, deger in alanlar.items():
        sayfa.fill(f'[name="{ad}"]', deger)
    kutu = sayfa.locator('input[name="muhendis_alanlari"]').first
    if not kutu.is_checked():
        kutu.check()


def senaryo(kok: str, goruntu: Path | None) -> list[str]:
    sorunlar: list[str] = []
    bugun = date.today()
    # 10 günden ileri bir pazartesi başlangıç.
    bas = bugun + timedelta(days=35 + (-(bugun + timedelta(days=35)).weekday()) % 7)
    with sync_playwright() as p:
        tarayici = p.chromium.launch(channel="chrome")
        for genislik in (1440, 390):
            sayfa = tarayici.new_page(viewport={"width": genislik, "height": 900})
            sayfa.on(
                "console", lambda m: m.type == "error" and sorunlar.append(f"konsol: {m.text}")
            )
            sayfa.on("pageerror", lambda e: sorunlar.append(f"sayfa hatası: {e}"))

            def cek(ad: str, s: Page = sayfa, g: int = genislik) -> None:
                if goruntu:
                    s.wait_for_timeout(800)  # açılış hareketi bitsin
                    s.screenshot(path=str(goruntu / f"W-30-yeni-{ad}-{g}.png"), full_page=True)

            # Giriş → bir öğrencinin masası → menüdeki "Yeni başvuru".
            sayfa.goto(kok + "index.html")
            sayfa.locator(".v-liste a").first.click()
            if genislik < 900 and sayfa.locator(".menu-dugmesi").is_visible():
                sayfa.locator(".menu-dugmesi").click()
            sayfa.get_by_role("link", name="Yeni başvuru").first.click()
            expect(sayfa).to_have_url(kok + "ogrenci-yeni/basvuru.html")
            expect(sayfa.locator(".form-sayfa h1")).to_have_text("Yeni başvuru")
            cek("bos")

            gonder = sayfa.get_by_role("button", name="Başvuruyu gönder")
            sonuc = sayfa.locator("#tanitim-sonuc")
            # 1) Boş form: tarayıcının kendi doğrulaması gönderimi durdurur.
            gonder.click()
            gecerli = "document.querySelector('form[data-tanitim-acik]').checkValidity()"
            if sonuc.is_visible() or sayfa.evaluate(gecerli):
                sorunlar.append(f"{genislik}: boş form gönderildi")
            # 2) Bitiş başlangıçtan önce.
            _doldur(sayfa, bas, bas - timedelta(days=3))
            gonder.click()
            expect(sayfa.locator("#hata-bitis")).to_contain_text("Bitiş başlangıçtan sonra olmalı")
            cek("hata-tarih")
            # 3) 20 iş gününden kısa.
            _doldur(sayfa, bas, bas + timedelta(days=9))
            gonder.click()
            expect(sayfa.locator("#hata-bitis")).to_contain_text("tam 20 iş günü")
            # 3b) K-38: cumartesi beyan edilince aynı aralıkta cumartesiler de sayılır
            # (iki durumda da 20'nin altında kalan aralık: form gönderilmez, sayı hatada görünür).
            _doldur(sayfa, bas, bas + timedelta(days=15))
            sayilar = []
            for cevap in ("H", "E"):
                # Radyo görsel olarak gizli: etiketine tıklanır.
                sayfa.locator(f'label:has(input[name="cumartesi"][value="{cevap}"])').click()
                gonder.click()
                hata = sayfa.locator("#hata-bitis")
                expect(hata).to_contain_text("şu an")
                sayilar.append(int(re.search(r"şu an (\d+)", hata.inner_text()).group(1)))
            if not sayilar[0] < sayilar[1]:
                sorunlar.append(f"{genislik}: cumartesi sayılmadı {sayilar}")
            sayfa.locator('label:has(input[name="cumartesi"][value="H"])').click()
            # 4) Başlangıç bugünden 10 günden yakın (son başvuru günü geçmiş).
            yakin = bugun + timedelta(days=5)
            _doldur(sayfa, yakin, yakin + timedelta(days=60))
            gonder.click()
            expect(sayfa.locator("#hata-baslangic")).to_contain_text("en az 10 gün")
            if sonuc.is_visible():
                sorunlar.append(f"{genislik}: hatalı form gönderildi")
            # 5) Geçerli giriş (tam 20 iş günü, sunucu hesabı): sonuç görünür, form gizlenir.
            _doldur(sayfa, bas, is_gunleri(bas, bas + timedelta(days=60), False)[19])
            gonder.click()
            expect(sonuc).to_be_visible()
            expect(sonuc).to_contain_text("Başvurun gönderildi")
            expect(sonuc).to_contain_text(
                "Tanıtım: gerçek sistemde kayıt oluşur ve komisyona gider."
            )
            expect(sayfa.locator(".form-sayfa")).to_be_hidden()
            cek("gonderildi")
            # 6) Sonraki adım: incelemedeki örnek öğrencinin masası.
            sonuc.get_by_role("link", name="Sonraki adımı gör").click()
            expect(sayfa.locator("#om-baslik")).to_be_visible()
            sayfa.go_back()
            sayfa.reload()
            sonuc = sayfa.locator("#tanitim-sonuc")
            expect(sonuc).to_be_hidden()  # hiçbir şey saklanmaz: yenileyince form baştan
            sayfa.close()
        # JS kapalıyken gönderim hiçbir ağ isteği yapmaz (method="dialog").
        baglam = tarayici.new_context(java_script_enabled=False)
        sayfa = baglam.new_page()
        sayfa.goto(kok + "ogrenci-yeni/basvuru.html", wait_until="networkidle")
        istekler: list[str] = []
        sayfa.on("request", lambda r: istekler.append(f"{r.method} {r.url}"))
        sayfa.fill('[name="firma_adi"]', "Deneme Yazılım")
        sayfa.locator('form[data-tanitim-acik] button[type="submit"]').first.click()
        sayfa.wait_for_timeout(800)
        if istekler or sayfa.url != kok + "ogrenci-yeni/basvuru.html":
            sorunlar.append(f"JS kapalıyken gönderim: {istekler or sayfa.url}")
        baglam.close()
        tarayici.close()
    return sorunlar


def main() -> int:
    klasor = Path(sys.argv[1]).resolve()
    goruntu = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None
    sunucu = ThreadingHTTPServer(("127.0.0.1", 0), partial(Sessiz, directory=str(klasor)))
    Thread(target=sunucu.serve_forever, daemon=True).start()
    try:
        sorunlar = senaryo(f"http://127.0.0.1:{sunucu.server_port}/", goruntu)
    finally:
        sunucu.shutdown()
    for satir in sorunlar:
        print("   ", satir)
    print(f"yeni başvuru senaryosu: {'TAMAM' if not sorunlar else f'{len(sorunlar)} sorun'}")
    return int(bool(sorunlar))


if __name__ == "__main__":
    sys.exit(main())
