from django.apps import AppConfig
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


class BasvurularConfig(AppConfig):
    name = "basvurular"
    verbose_name = "Staj başvuruları"

    def ready(self) -> None:
        # W-41 (Ö1): tanıtım girişi gerçek hesaplara şifresiz girer; yayında başlatılmaz.
        if settings.DEMO_GIRIS and not settings.DEBUG:
            raise ImproperlyConfigured("DEMO_GIRIS yalnız DEBUG açıkken kullanılabilir.")
