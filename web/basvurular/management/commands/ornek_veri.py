from argparse import ArgumentParser
from functools import partial
from secrets import token_urlsafe

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ...models import Basvuru, Kullanici
from ...tanitim_verisi import tanitim_verisi_olustur


class Command(BaseCommand):
    help = "Geliştirme için sentetik kullanıcılar ve bir başvuru oluşturur."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            "--tanitim", action="store_true", help="Her durumdan sentetik başvurular da oluşturur."
        )

    def handle(self, *args: object, tanitim: bool = False, **options: object) -> None:
        if tanitim and not (settings.DEBUG or settings.DEMO_GIRIS):
            raise CommandError("tanıtım verisi yalnız geliştirme/tanıtım ortamında")
        hesaplar = (
            (Kullanici.Rol.OGRENCI, "ogrenci@ornek.test", "Öğrenci"),
            (Kullanici.Rol.KOMISYON, "komisyon@ornek.test", "Komisyon"),
            (Kullanici.Rol.YONETICI, "yonetici@ornek.test", "Yönetici"),
        )
        yeni_hesaplar: list[tuple[str, str]] = []
        with transaction.atomic():
            for rol, email, soyad in hesaplar:
                sifre = token_urlsafe(18)
                yonetici = rol == Kullanici.Rol.YONETICI
                kullanici, yeni = Kullanici.objects.get_or_create(
                    email=email,
                    defaults={
                        "first_name": "Örnek",
                        "last_name": soyad,
                        "rol": rol,
                        "password": partial(make_password, sifre),
                        "is_staff": yonetici,
                        "is_superuser": yonetici,
                    },
                )
                if kullanici.rol != rol:
                    raise CommandError(f"{email} hesabı beklenen rolde değil.")
                if yeni:
                    yeni_hesaplar.append((email, sifre))
                if rol == Kullanici.Rol.OGRENCI:
                    basvuru_alanlari = {
                        "ogrenci": kullanici,
                        "staj_turu": Basvuru.StajTuru.ZORUNLU_1,
                    }
                    if not Basvuru.objects.filter(**basvuru_alanlari).exists():
                        Basvuru.objects.create(**basvuru_alanlari)

        for email, sifre in yeni_hesaplar:
            self.stdout.write(f"{email} — geçici şifre: {sifre}")
        if tanitim:
            komisyon = Kullanici.objects.get(email="komisyon@ornek.test")
            yeni = tanitim_verisi_olustur(komisyon)
            self.stdout.write(f"Tanıtım verisi: {yeni} yeni başvuru.")
        self.stdout.write(self.style.SUCCESS("Örnek veri hazır."))
