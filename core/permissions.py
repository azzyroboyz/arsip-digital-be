from rest_framework.permissions import BasePermission, SAFE_METHODS


class IsAdminRole(BasePermission):
    message = "Hanya administrator yang boleh melakukan aksi ini."

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(user and user.is_authenticated and getattr(user, "is_admin_role", False))


class IsArchivistOrReadOnly(BasePermission):
    """Semua pengguna boleh membaca; hanya arsiparis/admin boleh menulis."""

    message = "Hanya arsiparis atau administrator yang boleh mengubah data ini."

    def has_permission(self, request, view) -> bool:
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if request.method in SAFE_METHODS:
            return True
        return bool(getattr(user, "is_archivist", False))