"""Statik tanıtımı yerel sunucuda Chrome ile baştan sona gezer; hata sayısı sıfır değilse 1 döner.

Koyu (1440, 390) ve açık temada (1440) gezilir. Ayrıca her tıklanabilir satırın bir sayfaya
gittiği, her görünür düğmenin bir iş yaptığı ya da görünür bir not çıkardığı denenir.

env -u VIRTUAL_ENV uv run --with playwright python scripts/statik_tara.py <çıktı klasörü>
"""

import re
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urldefrag

from playwright.sync_api import Error as PlaywrightHatasi
from playwright.sync_api import sync_playwright

GORUNUMLER = ((1440, "koyu"), (390, "koyu"), (1440, "acik"))
# Tıklamadan önce/sonra karşılaştırılan sayfa durumu: adres, kök öznitelikleri ve görünür metin.
DURUM = (
    "() => [location.href, document.documentElement.dataset.tema, document.body.innerText,"
    " document.querySelectorAll('[open], [aria-expanded=true], .acik').length].join('|')"
)
NOT = ".tanitim-ipucu"
# Bilgi sayfasındaki resmî üniversite bağlantıları (statik_tanitim.RESMI ile aynı): gezilmez.
RESMI = re.compile(r"https://([\w-]+\.)*balikesir\.edu\.tr(/|$)")


def ac(sayfa, adres: str, **secenek) -> None:  # noqa: ANN001, ANN003
    """Yük altında Chrome bazen gezinmeyi keser ya da zaman aşımına düşer: bir kez daha dener."""
    try:
        sayfa.goto(adres, **secenek)
    except PlaywrightHatasi:
        sayfa.goto(adres, **secenek)


class Sessiz(SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass


def tara(kok: str) -> int:
    sorunlar: dict[str, set[str]] = {
        "konsol hatası": set(), "kırık bağlantı": set(),
        "hatalı yanıt": set(), "yatay kaydırma": set(),
        "kapalı bağlantı": set(), "ölü satır": set(), "ölü düğme": set(),
        "engellenen bağlantı": set(),
    }
    sayfalar: set[str] = set()
    with sync_playwright() as p:
        tarayici = p.chromium.launch(channel="chrome")
        for genislik, tema in GORUNUMLER:
            baglam = tarayici.new_context(viewport={"width": genislik, "height": 900})
            # PDF görüntüleyici çerçevesinde localStorage yok: hata olarak sayılmasın.
            baglam.add_init_script(
                f"try {{ localStorage.setItem('tema', '{tema}') }} catch (e) {{}}"
            )
            sayfa = baglam.new_page()

            def konsol(m, s=sayfa, g=genislik) -> None:
                if m.type == "error":
                    sorunlar["konsol hatası"].add(f"{g} {s.url}: {m.text}")

            def yanit(y, g=genislik) -> None:
                if y.status >= 400:
                    sorunlar["hatalı yanıt"].add(f"{g} {y.status} {y.url}")

            sayfa.on("console", konsol)
            sayfa.on("pageerror", lambda e, g=genislik: sorunlar["konsol hatası"].add(f"{g} {e}"))
            baglam.on("response", yanit)
            kuyruk, gorulen = [kok + "index.html"], {kok + "index.html"}
            dosyalar: set[str] = set()
            while kuyruk:
                adres = kuyruk.pop()
                ac(sayfa, adres, wait_until="networkidle")
                if sayfa.evaluate(
                    "document.documentElement.scrollWidth > document.documentElement.clientWidth"
                ):
                    sorunlar["yatay kaydırma"].add(f"{genislik} {tema} {adres}")
                # Görünen her bağlantı bir sayfaya gitmeli: "kapalı" not bağlantısı kalmamalı.
                for metin in sayfa.eval_on_selector_all(
                    "a[data-kapali]", "els => els.filter(e => e.offsetParent).map(e => e.innerText)"
                ):
                    sorunlar["kapalı bağlantı"].add(f"{adres}: {metin.strip()}")
                # SVG içindeki <a> için href nesnedir: öznitelikten mutlak adrese çevrilir.
                hedefler = sayfa.eval_on_selector_all(
                    "a[href], iframe[src], img[src]",
                    "els => els.map(e => new URL(e.getAttribute('href') ?? e.getAttribute('src'),"
                    " document.baseURI).href)",
                )
                for hedef in (urldefrag(h).url for h in hedefler):
                    if not hedef.startswith(kok):
                        if not hedef.startswith(("data:", "mailto:", "tel:")) and not RESMI.match(
                            hedef
                        ):
                            sorunlar["kırık bağlantı"].add(f"{adres} → dış adres {hedef}")
                    elif hedef.endswith(".html"):
                        if hedef not in gorulen:
                            gorulen.add(hedef)
                            kuyruk.append(hedef)
                    elif hedef not in dosyalar:
                        dosyalar.add(hedef)
                        durum = baglam.request.get(hedef).status
                        if durum >= 400:
                            sorunlar["kırık bağlantı"].add(f"{adres} → {durum} {hedef}")
            sorunlar["kırık bağlantı"] |= {
                f"ulaşılan sayfa yok: {u}" for u in gorulen
                if baglam.request.get(u).status >= 400
            }
            print(f"{genislik}px {tema}: {len(gorulen)} sayfa, {len(dosyalar)} dosya gezildi")
            sayfalar |= gorulen
            baglam.close()
        tikla(tarayici, sorted(sayfalar), sorunlar)
        tarayici.close()
    for ad, liste in sorunlar.items():
        print(f"{ad}: {len(liste)}")
        for satir in sorted(liste)[:20]:
            print("   ", satir)
    return int(any(sorunlar.values()))


def tikla(tarayici, sayfalar: list[str], sorunlar: dict[str, set[str]]) -> None:  # noqa: ANN001
    """Satır ve düğmeler kullanıcı gibi (fare konumuna) tıklanır; sayfa her seferinde yenilenir."""
    # Hareket kapalı: açılıştaki sayı akışı "düğme bir şey değiştirdi" sanılmasın.
    sayfa = tarayici.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")

    def ortasina(konum) -> None:  # noqa: ANN001
        konum.scroll_into_view_if_needed()
        kutu = konum.bounding_box()
        sayfa.mouse.click(kutu["x"] + kutu["width"] / 2, kutu["y"] + kutu["height"] / 2)

    for adres in sayfalar:
        ac(sayfa, adres)
        satirlar = sayfa.locator(".tablo-tikla tbody tr:has(a.evrak)")
        for i in range(satirlar.count()):
            ac(sayfa, adres)
            satir = satirlar.nth(i)
            hedef = satir.locator("a.evrak").evaluate("a => a.href")
            # Bağlantının kendisine değil, satırdaki boş bir hücreye (firma) tıklanır.
            ortasina(satir.locator("td").nth(2))
            try:
                sayfa.wait_for_url(hedef, timeout=3000)
            except Exception:  # noqa: BLE001
                sorunlar["ölü satır"].add(f"{adres}: {i + 1}. satır → {sayfa.url}")
        dugmeler = sayfa.locator("button:visible")
        for i in range(dugmeler.count()):
            ac(sayfa, adres)
            dugme = dugmeler.nth(i)
            if not dugme.is_visible():
                continue
            ad = (dugme.inner_text() or dugme.get_attribute("aria-label") or "").strip()
            dugme.scroll_into_view_if_needed()
            once = sayfa.evaluate(DURUM)
            ortasina(dugme)
            sayfa.wait_for_timeout(250)
            try:
                ayni = sayfa.url == adres and sayfa.evaluate(DURUM) == once
                # Boş zorunlu alan: tarayıcı kendi uyarısını gösterir (DOM değişmez).
                uyardi = dugme.evaluate("b => b.form ? !b.form.checkValidity() : false")
                notu = sayfa.locator(NOT)
                not_gorunur = notu.count() and notu.first.is_visible()
            except Exception:  # noqa: BLE001 — gezinme sürerken: düğme bir sayfa açtı
                ayni = False
            if ayni and not not_gorunur and not uyardi:
                sorunlar["ölü düğme"].add(f"{adres}: {ad[:40]}")
        ust_cubuk(sayfa, adres, sorunlar)
    sayfa.close()


# Bağlantının tam altına (aynı x'te) bir kapalı denetim gelecek kadar kaydırır; yoksa sona.
KAYDIR = """a => {
  const b = a.getBoundingClientRect(), x = b.left + b.width / 2, y = b.top + b.height / 2;
  const el = [...document.querySelectorAll("form[aria-disabled] :disabled")].find(e => {
    const r = e.getBoundingClientRect();
    return r.width && r.left <= x && x <= r.right;
  });
  if (!el) { scrollTo(0, document.body.scrollHeight); return; }
  const r = el.getBoundingClientRect();
  scrollTo(0, r.top + scrollY - y + Math.min(r.height / 2, 4));
}"""


def ust_cubuk(sayfa, adres: str, sorunlar: dict[str, set[str]]) -> None:  # noqa: ANN001
    """Kaymış sayfada üst çubuk ve kişi menüsü bağlantıları gerçekten sayfa açmalı."""
    ac(sayfa, adres)
    hedefler = sayfa.eval_on_selector_all(
        ".cubuk a[href]:not([href^='#']), .kisi-menu a[href]:not([href^='#'])",
        "els => els.map(a => [a.href, !!a.closest('.kisi-menu'), a.getAttribute('href')])",
    )
    for hedef, menude, ad in hedefler:
        ac(sayfa, adres)
        if menude:
            sayfa.locator(".kim-harf").click()
        baglanti = sayfa.locator(f'.cubuk a[href="{ad}"]:visible').first
        if not baglanti.count():  # dar ekranda menü kapalı: denenmez
            continue
        for _ in range(2):  # kayınca çubuk küçülür: ikinci ölçüm kaymış hâle göre
            baglanti.evaluate(KAYDIR)
            sayfa.wait_for_timeout(150)
        kutu = baglanti.bounding_box()
        sayfa.mouse.click(kutu["x"] + kutu["width"] / 2, kutu["y"] + kutu["height"] / 2)
        try:
            sayfa.wait_for_url(urldefrag(hedef).url, timeout=3000)
        except Exception:  # noqa: BLE001
            sorunlar["engellenen bağlantı"].add(f"{adres}: {ad} → {sayfa.url}")


def main() -> int:
    klasor = Path(sys.argv[1]).resolve()
    sunucu = ThreadingHTTPServer(("127.0.0.1", 0), partial(Sessiz, directory=str(klasor)))
    Thread(target=sunucu.serve_forever, daemon=True).start()
    try:
        return tara(f"http://127.0.0.1:{sunucu.server_port}/")
    finally:
        sunucu.shutdown()


if __name__ == "__main__":
    sys.exit(main())
