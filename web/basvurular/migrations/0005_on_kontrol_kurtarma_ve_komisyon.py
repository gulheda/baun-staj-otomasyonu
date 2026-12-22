from django.apps.registry import Apps
from django.db import migrations, models
from django.db.backends.base.schema import BaseDatabaseSchemaEditor


def mevcut_isleri_ve_yetkileri_guncelle(
    apps: Apps, schema_editor: BaseDatabaseSchemaEditor
) -> None:
    veritabani = schema_editor.connection.alias
    DenetimIsi = apps.get_model("basvurular", "DenetimIsi")
    DenetimIsi.objects.using(veritabani).filter(durum="CALISIYOR").update(
        alinma_zamani=models.F("guncelleme")
    )

    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    ContentType = apps.get_model("contenttypes", "ContentType")
    Kullanici = apps.get_model("basvurular", "Kullanici")
    grup, _ = Group.objects.using(veritabani).get_or_create(name="Komisyon")

    # İlk kurulumda post_migrate sinyali bu kayıtları henüz oluşturmamış olabilir.
    izinler = []
    for ad in ("Basvuru", "Belge", "DenetimIsi", "DenetimSonucu", "MaddeSonucu", "Itiraz"):
        model = apps.get_model("basvurular", ad)
        model_adi = model._meta.model_name
        tur, _ = ContentType.objects.using(veritabani).get_or_create(
            app_label="basvurular", model=model_adi
        )
        izin, _ = Permission.objects.using(veritabani).get_or_create(
            content_type=tur,
            codename=f"view_{model_adi}",
            defaults={"name": f"Can view {model._meta.verbose_name_raw}"},
        )
        izinler.append(izin)
    grup.permissions.add(*izinler)

    kullanicilar = Kullanici.objects.using(veritabani)
    komisyon = kullanicilar.filter(rol="KOMISYON")
    komisyon.update(is_staff=True)
    grup.user_set.add(*komisyon.values_list("pk", flat=True))
    kullanicilar.filter(rol="OGRENCI", is_staff=True).update(is_staff=False)


class Migration(migrations.Migration):
    dependencies = [
        ("basvurular", "0004_on_kontrol"),
    ]

    operations = [
        migrations.AddField(
            model_name="denetimisi",
            name="alinma_zamani",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunPython(mevcut_isleri_ve_yetkileri_guncelle, migrations.RunPython.noop),
    ]
