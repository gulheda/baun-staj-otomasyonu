"""Statik tanıtımı yerel sunucuda Chrome ile baştan sona gezer; hata sayısı sıfır değilse 1 döner.

env -u VIRTUAL_ENV uv run --with playwright python scripts/statik_tara.py <çıktı klasörü>
"""

import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urldefrag

from playwright.sync_api import sync_playwright

GENISLIKLER = (1440, 390)


class Sessiz(SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass


def tara(kok: str) -> int:
    sorunlar: dict[str, set[str]] = {
        "konsol hatası": set(), "kırık bağlantı": set(),
        "hatalı yanıt": set(), "yatay kaydırma": set(),
    }
    with sync_playwright() as p:
        tarayici = p.chromium.launch(channel="chrome")
        for genislik in GENISLIKLER:
            baglam = tarayici.new_context(viewport={"width": genislik, "height": 900})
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
                sayfa.goto(adres, wait_until="networkidle")
                if sayfa.evaluate(
                    "document.documentElement.scrollWidth > document.documentElement.clientWidth"
                ):
                    sorunlar["yatay kaydırma"].add(f"{genislik} {adres}")
                # SVG içindeki <a> için href nesnedir: öznitelikten mutlak adrese çevrilir.
                hedefler = sayfa.eval_on_selector_all(
                    "a[href], iframe[src], img[src]",
                    "els => els.map(e => new URL(e.getAttribute('href') ?? e.getAttribute('src'),"
                    " document.baseURI).href)",
                )
                for hedef in (urldefrag(h).url for h in hedefler):
                    if not hedef.startswith(kok):
                        if not hedef.startswith(("data:", "mailto:", "tel:")):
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
            print(f"{genislik}px: {len(gorulen)} sayfa, {len(dosyalar)} dosya gezildi")
            baglam.close()
        tarayici.close()
    for ad, liste in sorunlar.items():
        print(f"{ad}: {len(liste)}")
        for satir in sorted(liste)[:20]:
            print("   ", satir)
    return int(any(sorunlar.values()))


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
