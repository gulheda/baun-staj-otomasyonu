from django.db import migrations, models


def ek2_sifirla(apps, schema_editor):
    """K-38: devlet katkısı sorusu cevapsız olan eski başvurularda EK-2 gerekli sayılmaz."""
    apps.get_model("basvurular", "Basvuru").objects.filter(ek2_gerekli=True).update(
        ek2_gerekli=False
    )


class Migration(migrations.Migration):

    dependencies = [
        ("basvurular", "0016_bot_sorusu"),
    ]

    operations = [
        migrations.AddField(
            model_name="ek1formu",
            name="devlet_katkisi",
            field=models.CharField(
                blank=True,
                max_length=5,
                verbose_name="işyeri ücretin bir kısmını devletten isteyecek mi?",
            ),
        ),
        migrations.RunPython(ek2_sifirla, migrations.RunPython.noop),
    ]
