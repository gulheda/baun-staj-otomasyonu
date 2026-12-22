from functools import partial
from secrets import token_urlsafe

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ...models import Basvuru, Kullanici


class Command(BaseCommand):
    help = "Geliştirme için sentetik kullanıcılar ve bir başvuru oluşturur."

    def handle(self, *args: object, **options: object) -> None:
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
        self.stdout.write(self.style.SUCCESS("Örnek veri hazır."))
