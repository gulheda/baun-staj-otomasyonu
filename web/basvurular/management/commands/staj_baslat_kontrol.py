from django.core.management.base import BaseCommand

from ...staj_baslangici import staj_baslat_kontrol


class Command(BaseCommand):
    help = "Kabul belgesi yüklenmiş ve başlangıç günü gelmiş stajları başlatır."

    def handle(self, **options: object) -> None:
        sayi = staj_baslat_kontrol()
        self.stdout.write(f"Başlatılan staj sayısı {sayi}.")
