import hashlib

from rest_framework.views import exception_handler


def client_ip(request):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def sha256_of_uploaded_file(uploaded_file) -> str:
    """Hitung SHA-256 tanpa memuat seluruh berkas ke memori."""
    digest = hashlib.sha256()
    uploaded_file.seek(0)
    for chunk in uploaded_file.chunks():
        digest.update(chunk)
    uploaded_file.seek(0)
    return digest.hexdigest()


def log_action(user, action, obj=None, description="", request=None, object_type=None, object_id=None):
    from core.models import AuditLog

    if obj is not None:
        object_type = object_type or obj.__class__.__name__
        object_id = object_id or str(getattr(obj, "pk", ""))
    AuditLog.objects.create(
        user=user if getattr(user, "is_authenticated", False) else None,
        action=action,
        object_type=object_type or "",
        object_id=str(object_id or ""),
        description=description,
        ip_address=client_ip(request) if request is not None else None,
    )


def api_exception_handler(exc, context):
    """Samakan bentuk error: {"detail": "...", "errors": {...}}."""
    response = exception_handler(exc, context)
    if response is None:
        return response
    data = response.data
    detail = ""
    errors = None
    if isinstance(data, dict):
        if "detail" in data:
            detail = str(data["detail"])
        else:
            errors = data
            first = next(iter(data.values()), "")
            detail = str(first[0]) if isinstance(first, list) and first else str(first)
    elif isinstance(data, list):
        detail = str(data[0]) if data else "Terjadi kesalahan."
        errors = data
    response.data = {"detail": detail, "errors": errors}
    return response