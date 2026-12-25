import logging

from django.apps import AppConfig
from django.conf import settings


class BasvurularConfig(AppConfig):
    name = "basvurular"
    verbose_name = "Staj başvuruları"

    def ready(self) -> None:
        if settings.DEMO_GIRIS and not settings.DEBUG:
            logging.getLogger(__name__).warning(
                "DEMO_GIRIS açık ve DEBUG kapalı: öğrenci hesaplarına şifresiz girilebilir."
            )
