from argparse import ArgumentParser
from time import sleep

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from ...bildirimler import bekleyen_bildirimi_gonder
from ...denetim import bekleyen_isi_al, isi_yurut
from ...models import DenetimIsi
from ...staj_baslangici import staj_baslat_kontrol


class Command(BaseCommand):
    help = "Bekleyen EK-1 işlerini, bildirimleri ve günlük staj başlangıçlarını işler."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--bir-kez", action="store_true", help="Kuyruk boşalınca çık.")

    def handle(self, *, bir_kez: bool, **options: object) -> None:
        while True:
            close_old_connections()
            staj_baslat_kontrol(gunluk=True)
            bildirim_islendi = bekleyen_bildirimi_gonder()
            is_ = bekleyen_isi_al()
            if is_ is None:
                if bildirim_islendi:
                    continue
                if bir_kez:
                    return
                sleep(5)
                continue
            isi_yurut(is_)
            if not bir_kez and is_.durum == DenetimIsi.Durum.BEKLIYOR:
                sleep(5)
