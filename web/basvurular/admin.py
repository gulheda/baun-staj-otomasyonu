from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import AdminUserCreationForm, UserChangeForm
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse, HttpResponseNotAllowed
from simple_history.admin import SimpleHistoryAdmin
from simple_history.manager import HistoryManager

from .models import Basvuru, Kullanici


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
    readonly_fields = ("durum", "olusturma", "guncelleme")
    history_list_display = ("durum", "islem_yapan_eposta")
