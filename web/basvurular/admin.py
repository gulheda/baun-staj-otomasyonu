from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import AdminUserCreationForm, UserChangeForm
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse, HttpResponseNotAllowed
from django.urls import reverse
from django.utils.html import format_html
from simple_history.admin import SimpleHistoryAdmin
from simple_history.manager import HistoryManager

from .models import Basvuru, Belge, BelgeErisimKaydi, Kullanici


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


@admin.register(Kullanici)
class KullaniciAdmin(UserAdmin, SaltOkunurGecmisAdmin):
    form = KullaniciDuzenlemeFormu
    add_form = KullaniciEklemeFormu
    list_display = ("email", "first_name", "last_name", "rol", "is_active")
    list_filter = ("rol", "is_active", "is_staff")
    search_fields = ("email", "first_name", "last_name", "ogrenci_no")
    ordering = ("email",)
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Kimlik bilgileri", {"fields": ("first_name", "last_name", "rol", "ogrenci_no")}),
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

    def get_history_queryset(
        self, request: HttpRequest, history_manager: HistoryManager, pk_name: str, object_id: str
    ) -> QuerySet:
        return history_manager.filter(**{pk_name: object_id}).select_related("history_user")


@admin.register(Basvuru)
class BasvuruAdmin(SaltOkunurGecmisAdmin):
    list_display = ("id", "ogrenci", "staj_turu", "durum", "guncelleme")
    list_filter = ("durum",)
    list_select_related = ("ogrenci",)
    readonly_fields = ("durum", "olusturma", "guncelleme", "aydinlatma_okuma_zamani")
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
    list_display = ("belge", "kullanici", "erisim_zamani")
    list_select_related = ("belge", "kullanici")
    readonly_fields = list_display
