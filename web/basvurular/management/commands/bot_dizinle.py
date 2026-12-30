import sqlite3

from django.core.management.base import BaseCommand, CommandError

from basvurular.bot import sss_guncelle
from basvurular.bot_dizini import dizinle


class Command(BaseCommand):
    help = "Soru-cevap botunun bilgi dosyalarını SQLite FTS5 dizinine yazar."

    def handle(self, *args: object, **options: object) -> None:
        try:
            sayi = dizinle()
            sss_guncelle()  # dizin dosyası yeniden kurulunca sık sorulanlar da gelsin
        except (OSError, ValueError, sqlite3.Error) as hata:
            raise CommandError(str(hata)) from hata
        self.stdout.write(f"{sayi} parça dizinlendi.")
