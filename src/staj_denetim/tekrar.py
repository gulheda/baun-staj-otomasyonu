"""Belgeler arasında tekrarlanan gömülü görüntüler."""

from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations

from staj_denetim.pdf_yapisi import PdfIncelemesi


@dataclass(frozen=True, order=True)
class GoruntuKonumu:
    """Sayfa ve görüntü indisleri PdfIncelemesi içinde sıfırdan başlar."""

    belge_kimligi: str
    sayfa: int
    goruntu: int


@dataclass(frozen=True)
class TekrarGrubu:
    uyeler: tuple[GoruntuKonumu, ...]


def tekrar_gruplari(incelemeler: dict[str, PdfIncelemesi], esik: int = 6) -> list[TekrarGrubu]:
    """Farklı belgeler arasındaki eşleşmelerin bağlı bileşenlerini döndürür."""
    goruntuler = [
        (GoruntuKonumu(kimlik, i, j), goruntu)
        for kimlik, inceleme in incelemeler.items()
        for i, sayfa in enumerate(inceleme.sayfalar)
        for j, goruntu in enumerate(sayfa.gomulu_goruntuler)
        if not goruntu.tam_sayfa
    ]
    komsular: dict[GoruntuKonumu, set[GoruntuKonumu]] = defaultdict(set)
    for (a, ilk), (b, ikinci) in combinations(goruntuler, 2):
        if a.belge_kimligi == b.belge_kimligi:
            continue
        if ilk.sha256 == ikinci.sha256 or (ilk.dhash ^ ikinci.dhash).bit_count() <= esik:
            komsular[a].add(b)
            komsular[b].add(a)

    gruplar = []
    for baslangic in sorted(komsular):
        if baslangic not in komsular:
            continue
        uyeler = set()
        bekleyen = {baslangic}
        while bekleyen:
            konum = bekleyen.pop()
            uyeler.add(konum)
            bekleyen.update(komsular.pop(konum) - uyeler)
        gruplar.append(TekrarGrubu(tuple(sorted(uyeler))))
    return gruplar
