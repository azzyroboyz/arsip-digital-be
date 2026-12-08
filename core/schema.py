"""Ekstensi OpenAPI untuk skema autentikasi JWT kustom."""

from drf_spectacular.extensions import OpenApiAuthenticationExtension


class JWTAuthenticationScheme(OpenApiAuthenticationExtension):
    """Daftarkan Bearer JWT agar tombol Authorize di Swagger berfungsi."""

    target_class = "core.auth.JWTAuthentication"
    name = "BearerAuth"

    def get_security_definition(self, auto_schema):
        return {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT",
            "description": (
                "Tempel access token dari `/api/auth/login/` "
                "(contoh: `Authorization: Bearer <access_token>`)."
            ),
        }