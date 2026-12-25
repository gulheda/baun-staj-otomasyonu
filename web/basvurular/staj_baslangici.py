from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import Basvuru, OtomatikIslem, StajBaslatmaKontrolu


def staj_baslat_kontrol(*, gunluk: bool = False) -> int:
    simdi = timezone.now()
    bugun = timezone.localdate(simdi)
    kontrol, _ = StajBaslatmaKontrolu.objects.get_or_create(pk=1)
    kontroller = StajBaslatmaKontrolu.objects.filter(pk=kontrol.pk)
    if gunluk:
        if kontrol.son_calisma and timezone.localdate(kontrol.son_calisma) >= bugun:
            return 0
        kontroller = kontroller.filter(Q(son_calisma=None) | Q(son_calisma__date__lt=bugun))

    with transaction.atomic():
        # Zamanı aynı işlemde kaydet ve koşullu güncellemeyle iki işçinin yarışmasını önle.
        if not kontroller.update(son_calisma=simdi):
            return 0
        basvurular = Basvuru.objects.select_for_update().filter(
            durum=Basvuru.Durum.KABUL_BELGESI_YUKLENDI, baslangic_tarihi__lte=bugun
        ).order_by("pk")
        sayi = 0
        for basvuru in basvurular:
            basvuru.staji_baslat(OtomatikIslem.IS_AKISI)
            basvuru.save(update_fields=["durum"])
            sayi += 1
        return sayi
