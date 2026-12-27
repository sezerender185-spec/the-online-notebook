"""Yönetim paneli: hesaplar ve işlem kayıtları. Notlar bilerek eklenmedi (gizlilik)."""
from django.contrib import admin

from . import features
from .models import ActivityLog, User

admin.site.site_header = "The Online Notebook yönetimi"
admin.site.site_title = "The Online Notebook"


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("email", "full_name", "is_active", "is_staff", "created_at")
    list_filter = ("is_active", "is_staff")
    search_fields = ("email", "full_name")
    ordering = ("email",)
    fields = ("email", "full_name", "is_active", "is_staff", "created_at", "last_login")
    readonly_fields = ("created_at", "last_login")
    actions = ["suspend", "activate"]

    def has_add_permission(self, request):
        return False  # hesaplar kayıt sayfasından veya createsuperuser ile açılır

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if "is_active" in form.changed_data:
            features.log(request, "hesap etkinleştirildi" if obj.is_active else "hesap askıya alındı",
                         "kullanıcı #%d" % obj.pk)

    def _set_active(self, request, queryset, active, label):
        count = 0
        for user in queryset.exclude(pk=request.user.pk).exclude(is_active=active):
            user.is_active = active
            user.save(update_fields=["is_active"])
            features.log(request, label, "kullanıcı #%d" % user.pk)
            count += 1
        self.message_user(request, "%d hesap güncellendi." % count)

    @admin.action(description="Seçilen hesapları askıya al")
    def suspend(self, request, queryset):
        self._set_active(request, queryset, False, "hesap askıya alındı")

    @admin.action(description="Seçilen hesapları etkinleştir")
    def activate(self, request, queryset):
        self._set_active(request, queryset, True, "hesap etkinleştirildi")


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user", "action", "detail", "ip_address")
    list_filter = ("action",)
    search_fields = ("user__email", "detail")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
