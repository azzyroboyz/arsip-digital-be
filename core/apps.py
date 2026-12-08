from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core"
    verbose_name = "Arsip Digital Instansi"

    def ready(self):
        # Daftarkan skema autentikasi JWT ke drf-spectacular.
        from core import schema  # noqa: F401