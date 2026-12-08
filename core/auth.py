"""Autentikasi JWT ringan memakai PyJWT (tanpa dependency tambahan)."""
import datetime as dt
from typing import Optional, Tuple

import jwt
from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

ALGORITHM = "HS256"


def _base_payload(user) -> dict:
    now = dt.datetime.now(dt.timezone.utc)
    return {
        "sub": str(user.pk),
        "username": user.username,
        "role": user.role,
        "iat": now,
        "iss": "arsip-digital-instansi",
    }


def create_access_token(user) -> str:
    payload = _base_payload(user)
    payload["type"] = "access"
    payload["exp"] = dt.datetime.now(dt.timezone.utc) + dt.timedelta(
        hours=settings.TOKEN_EXPIRY_HOURS
    )
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=ALGORITHM)


def create_refresh_token(user) -> str:
    payload = _base_payload(user)
    payload["type"] = "refresh"
    payload["exp"] = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=7)
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=ALGORITHM)


def decode_token(token: str, expected_type: Optional[str] = None) -> dict:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationFailed("Token kedaluwarsa. Silakan login kembali.") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationFailed("Token tidak valid.") from exc
    if expected_type and payload.get("type") != expected_type:
        raise AuthenticationFailed("Jenis token tidak sesuai.")
    return payload


def user_from_token(token: str, expected_type: str = "access"):
    payload = decode_token(token, expected_type=expected_type)
    User = get_user_model()
    user = User.objects.filter(pk=payload.get("sub"), is_active=True).first()
    if not user:
        raise AuthenticationFailed("Pengguna tidak ditemukan atau tidak aktif.")
    return user


class JWTAuthentication(BaseAuthentication):
    keyword = "Bearer"

    def authenticate(self, request) -> Optional[Tuple[object, str]]:
        header = request.headers.get("Authorization", "")
        if not header:
            return None
        parts = header.split()
        if len(parts) != 2 or parts[0].lower() != self.keyword.lower():
            raise AuthenticationFailed("Format header Authorization harus 'Bearer <token>'.")
        user = user_from_token(parts[1])
        return (user, parts[1])

    def authenticate_header(self, request) -> str:
        return self.keyword