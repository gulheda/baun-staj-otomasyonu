"""K-38: soranı boş bot sorusu komisyonun yayımladığı sık sorulan sorudur (veri: 0019)."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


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
    ]
