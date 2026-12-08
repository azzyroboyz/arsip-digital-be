from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from core.models import (
    Archive,
    ArchiveFile,
    AuditLog,
    Category,
    Loan,
    Notification,
    RetentionSchedule,
    User,
)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    fieldsets = BaseUserAdmin.fieldsets + (
        ("Profil Instansi", {"fields": ("full_name", "role", "unit", "phone")}),
    )
    list_display = ("username", "full_name", "role", "unit", "is_active")
    list_filter = ("role", "unit", "is_active")


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "parent", "created_at")
    search_fields = ("code", "name")


class ArchiveFileInline(admin.TabularInline):
    model = ArchiveFile
    extra = 0


@admin.register(Archive)
class ArchiveAdmin(admin.ModelAdmin):
    list_display = ("kode_arsip", "title", "category", "classification", "status", "tanggal_arsip")
    list_filter = ("status", "classification", "archive_type", "category")
    search_fields = ("kode_arsip", "title", "description", "tags")
    inlines = [ArchiveFileInline]
    readonly_fields = ("kode_arsip", "retention_expiry", "views_count")


@admin.register(Loan)
class LoanAdmin(admin.ModelAdmin):
    list_display = ("archive", "borrower", "status", "start_date", "due_date")
    list_filter = ("status",)


@admin.register(RetentionSchedule)
class RetentionScheduleAdmin(admin.ModelAdmin):
    list_display = ("category", "active_years", "inactive_years")


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user", "action", "object_type", "object_id")
    list_filter = ("action", "object_type")


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user", "title", "is_read")
    list_filter = ("is_read",)