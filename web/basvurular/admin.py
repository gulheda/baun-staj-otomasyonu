from django import forms
from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import AdminUserCreationForm, UserChangeForm
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse, HttpResponseNotAllowed
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import URLPattern, URLResolver, path, reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.html import format_html
from django.views.decorators.http import require_http_methods
from simple_history.admin import SimpleHistoryAdmin
from simple_history.manager import HistoryManager

from .bildirimler import hatali_bildirimleri_yeniden_kuyruga_al
from .models import (
    Basvuru,
    Belge,
    BelgeErisimKaydi,
    Bildirim,
    DenetimIsi,
    DenetimSonucu,
    Ek1Formu,
    Itiraz,
    Kullanici,
    MaddeSonucu,
)


class SaltOkunurGecmisAdmin(SimpleHistoryAdmin):
    def history_form_view(
        self,
        request: HttpRequest,
        object_id: str,
        version_id: str,
        extra_context: dict | None = None,
    ) -> HttpResponse:
        if request.method not in {"GET", "HEAD"}:
            return HttpResponseNotAllowed(["GET", "HEAD"])
        return super().history_form_view(request, object_id, version_id, extra_context)


class KullaniciEklemeFormu(AdminUserCreationForm):
    class Meta(AdminUserCreationForm.Meta):
        model = Kullanici
        fields = ("email", "first_name", "last_name", "rol", "ogrenci_no")


class KullaniciDuzenlemeFormu(UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = Kullanici

    def clean(self) -> dict:
        alanlar = super().clean()
        gruplar, rol = alanlar.get("groups"), alanlar.get("rol")
        if gruplar is not None and rol is not None:
            grup_adi = Kullanici.KOMISYON_GRUBU
            if rol == Kullanici.Rol.KOMISYON:
                alanlar["groups"] = gruplar | Group.objects.filter(name=grup_adi)
            else:
                alanlar["groups"] = gruplar.exclude(name=grup_adi)
        return alanlar


class BildirimTercihiFormu(forms.ModelForm):
    class Meta:
        model = Kullanici
        fields = ("bildirim_al",)


@admin.register(Kullanici)
class KullaniciAdmin(UserAdmin, SaltOkunurGecmisAdmin):
    form = KullaniciDuzenlemeFormu
    add_form = KullaniciEklemeFormu
    list_display = ("email", "first_name", "last_name", "rol", "is_active")
    list_filter = ("rol", "is_active", "is_staff", "dogrulama_bekliyor")
    search_fields = ("email", "first_name", "last_name", "ogrenci_no")
    ordering = ("email",)
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (
            "Kimlik bilgileri",
            {
                "fields": (
                    "first_name", "last_name", "rol", "ogrenci_no", "bildirim_al",
                    "dogrulama_bekliyor",
                )
            },
        ),
        *UserAdmin.fieldsets[2:],
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "first_name",
                    "last_name",
                    "rol",
                    "ogrenci_no",
                    "usable_password",
                    "password1",
                    "password2",
                ),
            },
        ),
    )

    def save_model(self, request: HttpRequest, obj: Kullanici, form, change: bool) -> None:
        # W-40 (Ö5): yöneticinin kapattığı hesap üye olma bağlantısıyla yeniden açılamaz.
        if not obj.is_active and "is_active" in form.changed_data:
            obj.dogrulama_bekliyor = False
        super().save_model(request, obj, form, change)

    def get_urls(self) -> list[URLPattern | URLResolver]:
        return [
            path(
                "bildirim-tercihi/",
                self.admin_site.admin_view(self.bildirim_tercihi),
                name="basvurular_bildirim_tercihi",
            ),
            *super().get_urls(),
        ]

    @method_decorator(require_http_methods(["GET", "HEAD", "POST"]))
    def bildirim_tercihi(self, request: HttpRequest) -> HttpResponse:
        if request.user.rol != Kullanici.Rol.KOMISYON:
            raise PermissionDenied
        form = BildirimTercihiFormu(
            request.POST if request.method == "POST" else None, instance=request.user
        )
        if form.is_valid():
            form.save(commit=False).save(update_fields=["bildirim_al"])
            self.message_user(request, "Bildirim tercihiniz kaydedildi.", messages.SUCCESS)
            return redirect("admin:basvurular_bildirim_tercihi")
        return TemplateResponse(
            request,
            "basvurular/admin_bildirim_tercihi.html",
            {**self.admin_site.each_context(request), "title": "Bildirim tercihi", "form": form},
        )

    def get_history_queryset(
        self, request: HttpRequest, history_manager: HistoryManager, pk_name: str, object_id: str
    ) -> QuerySet:
        return history_manager.filter(**{pk_name: object_id}).select_related("history_user")


@admin.register(Basvuru)
class BasvuruAdmin(SaltOkunurGecmisAdmin):
    list_display = ("id", "ogrenci", "staj_turu", "durum", "guncelleme")
    list_filter = ("durum",)
    list_select_related = ("ogrenci",)
    # M1: tarih ve firma EK-1 ile birlikte değişir (_form_degisti); yönetimden ayrıca düzenlenmez.
    readonly_fields = (
        "durum", "olusturma", "guncelleme", "aydinlatma_okuma_zamani",
        "baslangic_tarihi", "bitis_tarihi", "firma_adi",
    )
    history_list_display = ("durum", "islem_yapan_eposta")


class SaltOkunurAdmin(admin.ModelAdmin):
    def has_view_permission(self, request: HttpRequest, obj: object | None = None) -> bool:
        return request.user.rol in {
            Kullanici.Rol.KOMISYON, Kullanici.Rol.YONETICI
        } and super().has_view_permission(request, obj)

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: object | None = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: object | None = None) -> bool:
        return False


@admin.register(Bildirim)
class BildirimAdmin(SaltOkunurAdmin):
    list_display = (
        "id", "basvuru", "paket", "alici_eposta", "hedef_durum", "durum", "deneme_sayisi"
    )
    list_filter = ("durum", "hedef_durum")
    list_select_related = ("basvuru", "paket")
    exclude = ("ek_dosya",)
    readonly_fields = (
        *list_display, "kaynak_durum", "konu", "metin", "hata_metni",
        "olusturma", "guncelleme", "alinma_zamani", "gonderilme_zamani",
    )
    actions = ("yeniden_kuyruga_al",)

    def get_fields(self, request: HttpRequest, obj: Bildirim | None = None) -> list[str]:
        alanlar = list(super().get_fields(request, obj))
        # Ö6: hesap e-postası doğrulama/şifre bağlantısı taşır; komisyon ve yönetici görmez.
        return [a for a in alanlar if a != "metin"] if obj and obj.hesap_epostasi else alanlar

    @admin.action(permissions=["view"], description="Hatalı bildirimleri yeniden kuyruğa al")
    def yeniden_kuyruga_al(self, request: HttpRequest, queryset: QuerySet[Bildirim]) -> None:
        sayi, hata = hatali_bildirimleri_yeniden_kuyruga_al(queryset)
        if hata:
            self.message_user(
                request, f"Büro paketi yeniden kuyruğa alınamadı. {hata}", messages.ERROR
            )
        if sayi or not hata:
            self.message_user(request, f"{sayi} bildirim yeniden kuyruğa alındı.")


@admin.register(Ek1Formu)
class Ek1FormuAdmin(SaltOkunurAdmin):
    list_display = ("basvuru", "ogrenci_no", "maskeli_kimlik", "firma_adi")
    exclude = ("tc_kimlik",)
    readonly_fields = ("maskeli_kimlik",)


@admin.register(Belge)
class BelgeAdmin(SaltOkunurAdmin):
    list_display = ("id", "basvuru", "tur", "ozgun_ad", "etkin", "yukleyen", "yukleme_zamani")
    list_filter = ("tur", "etkin")
    list_select_related = ("basvuru", "yukleyen")
    fields = (
        "basvuru",
        "tur",
        "ozgun_ad",
        "indir",
        "boyut",
        "sha256",
        "etkin",
        "yukleyen",
        "yukleme_zamani",
    )
    readonly_fields = fields

    @admin.display(description="Dosya")
    def indir(self, belge: Belge) -> str:
        return format_html('<a href="{}">İndir</a>', reverse("belge_indir", args=[belge.pk]))


@admin.register(BelgeErisimKaydi)
class BelgeErisimKaydiAdmin(SaltOkunurAdmin):
    list_display = ("belge", "paket", "kullanici", "erisim_zamani")
    list_select_related = ("belge", "paket", "kullanici")
    readonly_fields = list_display


@admin.register(DenetimIsi)
class DenetimIsiAdmin(SaltOkunurAdmin):
    list_display = ("id", "basvuru", "tur", "belge", "durum", "deneme_sayisi", "guncelleme")
    list_filter = ("durum",)
    list_select_related = ("basvuru", "belge")
    readonly_fields = (*list_display, "hata_metni", "alinma_zamani", "olusturma")
    actions = ("yeniden_kuyruga_al",)

    @admin.action(permissions=["view"], description="Hatalı veya çalışan işleri yeniden kuyruğa al")
    def yeniden_kuyruga_al(self, request: HttpRequest, queryset: QuerySet[DenetimIsi]) -> None:
        yeniden_alinabilir = (DenetimIsi.Durum.HATA, DenetimIsi.Durum.CALISIYOR)
        sayi = queryset.filter(durum__in=yeniden_alinabilir).update(
            durum=DenetimIsi.Durum.BEKLIYOR,
            deneme_sayisi=0,
            hata_metni="",
            alinma_zamani=None,
            guncelleme=timezone.now(),
        )
        self.message_user(request, f"{sayi} denetim işi yeniden kuyruğa alındı.")


class MaddeSonucuInline(admin.TabularInline):
    model = MaddeSonucu
    fields = ("madde", "baslik", "karar", "karar_turu", "gerekce", "kanit")
    readonly_fields = fields
    extra = 0
    can_delete = False

    def has_add_permission(self, request: HttpRequest, obj: DenetimSonucu | None = None) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: DenetimSonucu | None = None) -> bool:
        return False


@admin.register(DenetimSonucu)
class DenetimSonucuAdmin(SaltOkunurAdmin):
    list_display = ("id", "denetim_isi", "belge", "olusturma")
    list_select_related = ("denetim_isi", "belge")
    readonly_fields = list_display
    inlines = (MaddeSonucuInline,)


@admin.register(Itiraz)
class ItirazAdmin(SaltOkunurAdmin):
    list_display = ("id", "madde_sonucu", "olusturma")
    list_select_related = ("madde_sonucu",)
    readonly_fields = (*list_display, "metin")
