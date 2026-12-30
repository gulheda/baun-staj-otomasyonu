"""K-38: staj komisyonunun yayımladığı 8 sık sorulan soru. Soranı boş kayıtlar komisyonun
yanıtıdır; öğrenci adı yok. Tekrar çalışınca çoğaltmaz. Bot dizinine `bot_dizinle` ile girer."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

SORULAR = (
    (
        "Staj defterini teslim etmek zorunda mıyım, nasıl teslim ederim?",
        "Evet, defteri teslim etmeniz gerekir. Defteri eksiksiz ve okunaklı tarayıp tek PDF "
        "olarak sisteme yükleyin; kâğıt defteri yalnız istenirse verirsiniz. Süre yaz stajında "
        "güz yarıyılı başladıktan sonraki 30 gün, dönem içi stajda staj bittikten sonraki "
        "30 gündür. Defter teslim edilmeden sicil fişi kabul edilmez.",
    ),
    (
        "Sicil fişi zarfına imza ve kaşe gerekir mi?",
        "Zarfın kapandığı yere işyerinin kaşesi ya da mührü vurulmalı; yalnız imza yetmez. "
        "Böylece zarfın açılmadığı anlaşılır.",
    ),
    (
        "Erasmus stajımı zorunlu staja saydırabilir miyim?",
        "Evet. Önce Erasmus stajınızın bilgilerini staj komisyonuna bildirip onay alın. Staj "
        "defterini ve sicil fişini normal stajdaki gibi doldurup teslim edin.",
    ),
    (
        "Tarama uygulamasının sayfaya eklediği logo sorun olur mu?",
        "Belgenin okunmasını engellemiyorsa sorun olmaz.",
    ),
    (
        "Belgeleri tarayıcıyla mı taratmalıyım, fotoğrafını mı çekmeliyim?",
        "Fark etmez; önemli olan belgenin okunaklı yüklenmesidir.",
    ),
    (
        "Yalnız stajı kalmış öğrenci ne zaman staj yapabilir?",
        "Mezuniyet şartlarını tamamlamış, yalnız stajı kalmış öğrenci yıl boyunca istediği "
        "zaman staj yapabilir. Ders seçmesi gerekmez.",
    ),
    (
        "Sicil fişi zarfını öğrenci işleri mi mühürler?",
        "Hayır, zarfı işyeri kaşeler ya da mühürler.",
    ),
    (
        "Haftada iki günüm boş; dönem içi staj yapabilir miyim?",
        "Hayır. Dönem içi staj haftada en az üç gün yapılır.",
    ),
)


def sss_ekle(apps, schema_editor):
    BotSorusu = apps.get_model("basvurular", "BotSorusu")
    # Ters sırada: liste en yeniden başladığı için ekranda kaynaktaki sırayla görünür.
    for soru, yanit in reversed(SORULAR):
        BotSorusu.objects.get_or_create(
            soran=None,
            soru=soru,
            defaults={
                "yanit": yanit,
                "kaynaklar": ["Staj komisyonu"],
                "yapay_zeka": False,
                "durum": "ONAYLANDI",
                "sss": True,
            },
        )


def sss_kaldir(apps, schema_editor):
    BotSorusu = apps.get_model("basvurular", "BotSorusu")
    BotSorusu.objects.filter(soran=None, soru__in=[soru for soru, _ in SORULAR]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("basvurular", "0017_devlet_katkisi"),
    ]

    operations = [
        migrations.AlterField(
            model_name="botsorusu",
            name="soran",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="bot_sorulari",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.RunPython(sss_ekle, sss_kaldir),
    ]
