import csv
import datetime as dt

from django.contrib.auth import get_user_model
from django.db import connection
from django.db.models import Count, Q, Sum
from django.db.models.deletion import ProtectedError
from django.http import FileResponse, HttpResponse
from django.utils import timezone
from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
    OpenApiTypes,
    extend_schema,
    extend_schema_view,
    inline_serializer,
)
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.auth import create_access_token, create_refresh_token, user_from_token
from core.models import (
    Archive,
    ArchiveFile,
    AuditLog,
    Category,
    Loan,
    Notification,
    RetentionSchedule,
)
from core.pagination import StandardPagination
from core.permissions import IsAdminRole, IsArchivistOrReadOnly
from core.serializers import (
    ArchiveFileSerializer,
    ArchiveListSerializer,
    ArchiveSerializer,
    AuditLogSerializer,
    CategorySerializer,
    LoanSerializer,
    LoginSerializer,
    NotificationSerializer,
    RegisterSerializer,
    RetentionScheduleSerializer,
    UserSerializer,
)
from core.utils import log_action, sha256_of_uploaded_file

User = get_user_model()


# ---------------------------------------------------------------------------
# Contoh payload untuk dokumentasi Swagger (sample request & response)
# ---------------------------------------------------------------------------

ARCHIVE_EXAMPLE = {
    "id": 12,
    "kode_arsip": "ARS-2026-00012",
    "title": "Surat Keputusan Kepala Dinas Nomor 45 Tahun 2026",
    "description": "Penetapan tim pengelola arsip digital instansi.",
    "category": 3,
    "category_name": "Surat Keputusan",
    "category_code": "SK",
    "archive_type": "document",
    "archive_type_label": "Dokumen",
    "classification": "internal",
    "classification_label": "Terbatas",
    "status": "active",
    "status_label": "Aktif",
    "unit": "Sekretariat",
    "lokasi_fisik": "Rak A-03, Box 12",
    "tanggal_arsip": "2026-11-20",
    "retention_years": 5,
    "retention_expiry": "2031-11-20",
    "is_digital": True,
    "tags": "sk,kepegawaian,2026",
    "views_count": 18,
    "file_count": 1,
    "files": [
        {
            "id": 5,
            "original_name": "sk-45-2026.pdf",
            "size": 284133,
            "size_display": "277.5 KB",
            "content_type": "application/pdf",
            "checksum": "9f2c1d7ab54e8f0c3c1b9a6d4e2f7c8b1a3d5e7f9b0c2d4e6f8a1b3c5d7e9f01",
            "uploaded_by": 2,
            "uploaded_by_name": "Rina Arsiparis",
            "uploaded_at": "2026-11-21T09:15:00+07:00",
            "download_url": "/api/archives/12/download/?file_id=5",
        }
    ],
    "created_by": 2,
    "created_by_name": "Rina Arsiparis",
    "is_due_for_disposal": False,
    "days_until_expiry": 1815,
    "created_at": "2026-11-21T09:10:00+07:00",
    "updated_at": "2026-11-21T09:15:00+07:00",
}


def _paged(results, count=42, page=1, page_size=10):
    total_pages = max(1, -(-count // page_size))
    return {
        "count": count,
        "next": f"http://127.0.0.1:8003/api/archives/?page={page + 1}" if page < total_pages else None,
        "previous": None,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "results": results,
    }


class RegisterView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Autentikasi"],
        summary="Registrasi pengguna baru",
        request=RegisterSerializer,
        responses={201: OpenApiResponse(description="Pengguna berhasil dibuat")},
        examples=[
            OpenApiExample(
                "Contoh request",
                request_only=True,
                value={
                    "username": "rina",
                    "email": "rina@instansi.go.id",
                    "full_name": "Rina Arsiparis",
                    "unit": "Sekretariat",
                    "phone": "081234567890",
                    "password": "Rahasia123!",
                },
            ),
            OpenApiExample(
                "Contoh response 201",
                response_only=True,
                status_codes=["201"],
                value={
                    "message": "Registrasi berhasil. Silakan login.",
                    "user": {
                        "id": 3,
                        "username": "rina",
                        "email": "rina@instansi.go.id",
                        "full_name": "Rina Arsiparis",
                        "display_name": "Rina Arsiparis",
                        "role": "staff",
                        "role_label": "Staf",
                        "unit": "Sekretariat",
                        "phone": "081234567890",
                        "is_active": True,
                        "date_joined": "2026-12-04T10:00:00+07:00",
                    },
                },
            ),
        ],
    )
    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        log_action(user, AuditLog.Action.CREATE, user, f"Registrasi akun {user.username}", request)
        return Response(
            {"message": "Registrasi berhasil. Silakan login.", "user": UserSerializer(user).data},
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Autentikasi"],
        summary="Login dan dapatkan token JWT",
        request=LoginSerializer,
        responses={200: OpenApiResponse(description="Token akses dan refresh")},
        examples=[
            OpenApiExample(
                "Contoh request",
                request_only=True,
                value={"username": "admin", "password": "Admin12345!"},
            ),
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value={
                    "access": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxIn0.contoh-token",
                    "refresh": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxIn0.contoh-refresh",
                    "token_type": "Bearer",
                    "expires_in": 43200,
                    "user": {
                        "id": 1,
                        "username": "admin",
                        "email": "admin@instansi.go.id",
                        "full_name": "Administrator Sistem",
                        "display_name": "Administrator Sistem",
                        "role": "admin",
                        "role_label": "Administrator",
                        "unit": "Sekretariat",
                        "phone": "081200000001",
                        "is_active": True,
                        "date_joined": "2026-11-01T08:00:00+07:00",
                    },
                },
            ),
        ],
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        log_action(user, AuditLog.Action.LOGIN, user, f"Login {user.username}", request)
        return Response(
            {
                "access": create_access_token(user),
                "refresh": create_refresh_token(user),
                "token_type": "Bearer",
                "expires_in": 60 * 60 * 12,
                "user": UserSerializer(user).data,
            }
        )


class RefreshView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Autentikasi"],
        summary="Perbarui access token",
        request=inline_serializer(
            name="RefreshRequest", fields={"refresh": serializers.CharField()}
        ),
        responses={200: OpenApiResponse(description="Access token baru")},
        examples=[
            OpenApiExample(
                "Contoh request",
                request_only=True,
                value={"refresh": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxIn0.contoh-refresh"},
            ),
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value={
                    "access": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxIn0.token-baru",
                    "expires_in": 43200,
                },
            ),
        ],
    )
    def post(self, request):
        token = (request.data or {}).get("refresh", "")
        if not token:
            return Response({"detail": "Refresh token wajib diisi."}, status=400)
        user = user_from_token(token, expected_type="refresh")
        return Response({"access": create_access_token(user), "expires_in": 60 * 60 * 12})


class MeView(APIView):
    @extend_schema(
        tags=["Autentikasi"],
        summary="Profil pengguna saat ini",
        responses={200: UserSerializer},
        examples=[
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value={
                    "id": 1,
                    "username": "admin",
                    "email": "admin@instansi.go.id",
                    "full_name": "Administrator Sistem",
                    "display_name": "Administrator Sistem",
                    "role": "admin",
                    "role_label": "Administrator",
                    "unit": "Sekretariat",
                    "phone": "081200000001",
                    "is_active": True,
                    "date_joined": "2026-11-01T08:00:00+07:00",
                },
            )
        ],
    )
    def get(self, request):
        return Response(UserSerializer(request.user).data)

    @extend_schema(
        tags=["Autentikasi"],
        summary="Perbarui profil sendiri",
        request=UserSerializer,
        responses={200: UserSerializer},
        examples=[
            OpenApiExample(
                "Contoh request",
                request_only=True,
                value={"full_name": "Rina Arsiparis Utama", "unit": "Bidang Kearsipan", "phone": "081298765432"},
            )
        ],
    )
    def patch(self, request):
        serializer = UserSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        log_action(request.user, AuditLog.Action.UPDATE, request.user, "Memperbarui profil", request)
        return Response(serializer.data)


@extend_schema_view(
    retrieve=extend_schema(
        tags=["Pengguna"],
        summary="Detail pengguna",
        responses={200: UserSerializer},
        examples=[
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value={
                    "id": 2,
                    "username": "arsiparis",
                    "email": "arsiparis@instansi.go.id",
                    "full_name": "Arsiparis Utama",
                    "display_name": "Arsiparis Utama",
                    "role": "archivist",
                    "role_label": "Arsiparis",
                    "unit": "Sekretariat",
                    "phone": "081200000002",
                    "is_active": True,
                    "date_joined": "2026-11-01T08:05:00+07:00",
                },
            )
        ],
    ),
    partial_update=extend_schema(
        tags=["Pengguna"],
        summary="Ubah data pengguna",
        request=inline_serializer(
            name="UserPatchRequest",
            fields={
                "full_name": serializers.CharField(required=False),
                "email": serializers.EmailField(required=False),
                "role": serializers.ChoiceField(choices=User.Role.choices, required=False),
                "unit": serializers.CharField(required=False),
                "phone": serializers.CharField(required=False),
                "is_active": serializers.BooleanField(required=False),
                "password": serializers.CharField(required=False, write_only=True),
            },
        ),
        responses={200: UserSerializer},
        examples=[
            OpenApiExample(
                "Contoh request",
                request_only=True,
                value={
                    "role": "archivist",
                    "unit": "Sekretariat",
                    "phone": "081233334444",
                    "is_active": True,
                },
            ),
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value={
                    "id": 4,
                    "username": "budi",
                    "email": "budi@instansi.go.id",
                    "full_name": "Budi Staf Umum",
                    "display_name": "Budi Staf Umum",
                    "role": "archivist",
                    "role_label": "Arsiparis",
                    "unit": "Sekretariat",
                    "phone": "081233334444",
                    "is_active": True,
                    "date_joined": "2026-12-04T10:20:00+07:00",
                },
            ),
        ],
    ),
)
class UserViewSet(viewsets.ModelViewSet):
    queryset = User.objects.all().order_by("username")
    serializer_class = UserSerializer
    permission_classes = [IsAdminRole]
    pagination_class = StandardPagination
    http_method_names = ["get", "post", "patch", "head", "options"]

    @extend_schema(
        tags=["Pengguna"],
        summary="Daftar pengguna",
        parameters=[OpenApiParameter("search", str, description="Cari username/nama/unit")],
        responses={200: OpenApiResponse(description="Daftar pengguna terpaginasi")},
        examples=[
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value=_paged(
                    [
                        {
                            "id": 1,
                            "username": "admin",
                            "email": "admin@instansi.go.id",
                            "full_name": "Administrator Sistem",
                            "display_name": "Administrator Sistem",
                            "role": "admin",
                            "role_label": "Administrator",
                            "unit": "Sekretariat",
                            "phone": "081200000001",
                            "is_active": True,
                            "date_joined": "2026-11-01T08:00:00+07:00",
                        }
                    ],
                    count=3,
                ),
            )
        ],
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def get_queryset(self):
        qs = super().get_queryset()
        search = self.request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(username__icontains=search)
                | Q(full_name__icontains=search)
                | Q(unit__icontains=search)
            )
        return qs

    @extend_schema(
        tags=["Pengguna"],
        summary="Tambah pengguna",
        request=inline_serializer(
            name="UserCreateRequest",
            fields={
                "username": serializers.CharField(),
                "email": serializers.EmailField(),
                "full_name": serializers.CharField(),
                "role": serializers.ChoiceField(choices=User.Role.choices),
                "unit": serializers.CharField(required=False),
                "phone": serializers.CharField(required=False),
                "password": serializers.CharField(write_only=True),
            },
        ),
        responses={201: UserSerializer},
        examples=[
            OpenApiExample(
                "Contoh request",
                request_only=True,
                value={
                    "username": "budi",
                    "email": "budi@instansi.go.id",
                    "full_name": "Budi Staf Umum",
                    "role": "staff",
                    "unit": "Umum",
                    "phone": "081211112222",
                    "password": "Rahasia123!",
                },
            ),
            OpenApiExample(
                "Contoh response 201",
                response_only=True,
                status_codes=["201"],
                value={
                    "id": 4,
                    "username": "budi",
                    "email": "budi@instansi.go.id",
                    "full_name": "Budi Staf Umum",
                    "display_name": "Budi Staf Umum",
                    "role": "staff",
                    "role_label": "Staf",
                    "unit": "Umum",
                    "phone": "081211112222",
                    "is_active": True,
                    "date_joined": "2026-12-04T10:20:00+07:00",
                },
            ),
        ],
    )
    def create(self, request, *args, **kwargs):
        password = request.data.get("password")
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        if password:
            user.set_password(password)
            user.save(update_fields=["password"])
        log_action(request.user, AuditLog.Action.CREATE, user, f"Tambah pengguna {user.username}", request)
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


@extend_schema_view(
    partial_update=extend_schema(
        tags=["Kategori"],
        summary="Ubah kategori",
        request=CategorySerializer,
        responses={200: CategorySerializer},
        examples=[
            OpenApiExample(
                "Contoh request",
                request_only=True,
                value={
                    "name": "Surat Keputusan",
                    "code": "SK",
                    "parent": 1,
                    "description": "Surat keputusan pejabat berwenang (revisi).",
                },
            ),
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value={
                    "id": 3,
                    "name": "Surat Keputusan",
                    "code": "SK",
                    "parent": 1,
                    "parent_name": "Tata Usaha",
                    "full_path": "Tata Usaha / Surat Keputusan",
                    "description": "Surat keputusan pejabat berwenang (revisi).",
                    "archive_count": 14,
                    "children_count": 0,
                    "created_at": "2026-11-02T09:00:00+07:00",
                    "updated_at": "2026-12-04T11:10:00+07:00",
                },
            ),
        ],
    ),
    destroy=extend_schema(
        tags=["Kategori"],
        summary="Hapus kategori",
        description="Kategori yang masih dipakai arsip atau punya sub-kategori tidak dapat dihapus.",
        responses={
            204: OpenApiResponse(description="Kategori dihapus"),
            409: OpenApiResponse(description="Kategori masih dipakai (ProtectedError)"),
        },
        examples=[
            OpenApiExample(
                "Contoh response 409",
                response_only=True,
                status_codes=["409"],
                value={"detail": "Kategori tidak dapat dihapus karena masih dipakai."},
            )
        ],
    ),
)
class CategoryViewSet(viewsets.ModelViewSet):
    serializer_class = CategorySerializer
    permission_classes = [IsArchivistOrReadOnly]
    pagination_class = StandardPagination
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    @extend_schema(
        tags=["Kategori"],
        summary="Daftar kategori arsip",
        parameters=[
            OpenApiParameter("search", str, description="Cari nama/kode kategori"),
            OpenApiParameter("parent", int, description="Filter berdasarkan id induk"),
        ],
        responses={200: OpenApiResponse(description="Daftar kategori terpaginasi")},
        examples=[
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value=_paged(
                    [
                        {
                            "id": 3,
                            "name": "Surat Keputusan",
                            "code": "SK",
                            "parent": 1,
                            "parent_name": "Tata Usaha",
                            "full_path": "Tata Usaha / Surat Keputusan",
                            "description": "Surat keputusan pejabat berwenang.",
                            "archive_count": 14,
                            "children_count": 0,
                            "created_at": "2026-11-02T09:00:00+07:00",
                            "updated_at": "2026-11-02T09:00:00+07:00",
                        }
                    ],
                    count=12,
                ),
            )
        ],
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def get_queryset(self):
        qs = Category.objects.select_related("parent").annotate(
            archive_count=Count("archives", distinct=True),
            children_count=Count("children", distinct=True),
        )
        search = self.request.query_params.get("search")
        if search:
            qs = qs.filter(Q(name__icontains=search) | Q(code__icontains=search))
        parent = self.request.query_params.get("parent")
        if parent:
            qs = qs.filter(parent_id=parent)
        return qs.order_by("code")

    @extend_schema(
        tags=["Kategori"],
        summary="Tambah kategori",
        request=CategorySerializer,
        responses={201: CategorySerializer},
        examples=[
            OpenApiExample(
                "Contoh request",
                request_only=True,
                value={
                    "name": "Surat Keputusan",
                    "code": "SK",
                    "parent": 1,
                    "description": "Surat keputusan pejabat berwenang.",
                },
            ),
            OpenApiExample(
                "Contoh response 201",
                response_only=True,
                status_codes=["201"],
                value={
                    "id": 3,
                    "name": "Surat Keputusan",
                    "code": "SK",
                    "parent": 1,
                    "parent_name": "Tata Usaha",
                    "full_path": "Tata Usaha / Surat Keputusan",
                    "description": "Surat keputusan pejabat berwenang.",
                    "archive_count": 0,
                    "children_count": 0,
                    "created_at": "2026-12-04T10:30:00+07:00",
                    "updated_at": "2026-12-04T10:30:00+07:00",
                },
            ),
        ],
    )
    def create(self, request, *args, **kwargs):
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        obj = serializer.save()
        log_action(self.request.user, AuditLog.Action.CREATE, obj, f"Tambah kategori {obj.code}", self.request)

    def perform_update(self, serializer):
        obj = serializer.save()
        log_action(self.request.user, AuditLog.Action.UPDATE, obj, f"Ubah kategori {obj.code}", self.request)

    def perform_destroy(self, instance):
        log_action(self.request.user, AuditLog.Action.DELETE, instance, f"Hapus kategori {instance.code}", self.request)
        try:
            instance.delete()
        except ProtectedError as exc:
            raise ValidationError(
                {"detail": "Kategori tidak dapat dihapus karena masih dipakai oleh arsip."}
            ) from exc

    @extend_schema(
        tags=["Kategori"],
        summary="Detail kategori",
        responses={200: CategorySerializer},
        examples=[
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value={
                    "id": 3,
                    "name": "Surat Keputusan",
                    "code": "SK",
                    "parent": 1,
                    "parent_name": "Tata Usaha",
                    "full_path": "Tata Usaha / Surat Keputusan",
                    "description": "Surat keputusan pejabat berwenang.",
                    "archive_count": 14,
                    "children_count": 0,
                    "created_at": "2026-11-02T09:00:00+07:00",
                    "updated_at": "2026-11-02T09:00:00+07:00",
                },
            )
        ],
    )
    def retrieve(self, request, *args, **kwargs):
        return super().retrieve(request, *args, **kwargs)


ARCHIVE_PARAMS = [
    OpenApiParameter("search", str, description="Cari judul, kode arsip, deskripsi, atau tag"),
    OpenApiParameter("category", int, description="Filter id kategori"),
    OpenApiParameter("status", str, description="draft | active | inactive | destroyed"),
    OpenApiParameter("classification", str, description="public | internal | confidential | secret"),
    OpenApiParameter("archive_type", str, description="text | document | image | audio | video | map"),
    OpenApiParameter("unit", str, description="Filter unit kerja"),
    OpenApiParameter("year", int, description="Filter tahun tanggal arsip"),
    OpenApiParameter("ordering", str, description="-created_at | created_at | title | tanggal_arsip | retention_expiry"),
    OpenApiParameter("page", int, description="Nomor halaman (default 1)"),
    OpenApiParameter("page_size", int, description="Jumlah per halaman (default 10, maks 100)"),
]


@extend_schema_view(
    list=extend_schema(
        tags=["Arsip"],
        summary="Daftar & pencarian arsip",
        parameters=ARCHIVE_PARAMS,
        responses={200: OpenApiResponse(description="Daftar arsip terpaginasi")},
        examples=[
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value=_paged(
                    [
                        {
                            "id": 12,
                            "kode_arsip": "ARS-2026-00012",
                            "title": "Surat Keputusan Kepala Dinas Nomor 45 Tahun 2026",
                            "category": 3,
                            "category_name": "Surat Keputusan",
                            "archive_type": "document",
                            "archive_type_label": "Dokumen",
                            "classification": "internal",
                            "classification_label": "Terbatas",
                            "status": "active",
                            "status_label": "Aktif",
                            "unit": "Sekretariat",
                            "tanggal_arsip": "2026-11-20",
                            "retention_expiry": "2031-11-20",
                            "is_digital": True,
                            "file_count": 1,
                            "views_count": 18,
                            "created_at": "2026-11-21T09:10:00+07:00",
                        }
                    ],
                    count=128,
                ),
            )
        ],
    ),
    create=extend_schema(
        tags=["Arsip"],
        summary="Tambah arsip",
        request=ArchiveSerializer,
        responses={201: ArchiveSerializer},
        examples=[
            OpenApiExample(
                "Contoh request",
                request_only=True,
                value={
                    "title": "Surat Keputusan Kepala Dinas Nomor 45 Tahun 2026",
                    "description": "Penetapan tim pengelola arsip digital instansi.",
                    "category": 3,
                    "archive_type": "document",
                    "classification": "internal",
                    "status": "active",
                    "unit": "Sekretariat",
                    "lokasi_fisik": "Rak A-03, Box 12",
                    "tanggal_arsip": "2026-11-20",
                    "retention_years": 5,
                    "tags": "sk,kepegawaian,2026",
                },
            ),
            OpenApiExample(
                "Contoh response 201",
                response_only=True,
                status_codes=["201"],
                value=ARCHIVE_EXAMPLE,
            ),
        ],
    ),
    retrieve=extend_schema(
        tags=["Arsip"],
        summary="Detail arsip",
        responses={200: ArchiveSerializer},
        examples=[
            OpenApiExample("Contoh response 200", response_only=True, value=ARCHIVE_EXAMPLE)
        ],
    ),
    update=extend_schema(
        tags=["Arsip"],
        summary="Ubah arsip (PUT)",
        request=ArchiveSerializer,
        responses={200: ArchiveSerializer},
        examples=[
            OpenApiExample(
                "Contoh request",
                request_only=True,
                value={
                    "title": "Surat Keputusan Kepala Dinas Nomor 45 Tahun 2026 (Revisi)",
                    "description": "Penetapan tim pengelola arsip digital instansi, revisi kedua.",
                    "category": 3,
                    "archive_type": "document",
                    "classification": "confidential",
                    "status": "active",
                    "unit": "Sekretariat",
                    "lokasi_fisik": "Rak A-03, Box 13",
                    "tanggal_arsip": "2026-11-20",
                    "retention_years": 10,
                    "tags": "sk,kepegawaian,revisi",
                },
            )
        ],
    ),
    partial_update=extend_schema(
        tags=["Arsip"],
        summary="Ubah sebagian arsip (PATCH)",
        request=ArchiveSerializer,
        responses={200: ArchiveSerializer},
        examples=[
            OpenApiExample(
                "Contoh request",
                request_only=True,
                value={"status": "inactive", "lokasi_fisik": "Gudang Arsip, Rak B-01"},
            )
        ],
    ),
    destroy=extend_schema(
        tags=["Arsip"],
        summary="Hapus arsip",
        responses={204: OpenApiResponse(description="Arsip dihapus")},
    ),
)
class ArchiveViewSet(viewsets.ModelViewSet):
    permission_classes = [IsArchivistOrReadOnly]
    pagination_class = StandardPagination
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        qs = (
            Archive.objects.select_related("category", "created_by")
            .annotate(file_count=Count("files", distinct=True))
            .all()
        )
        params = self.request.query_params
        search = params.get("search")
        if search:
            qs = qs.filter(
                Q(title__icontains=search)
                | Q(kode_arsip__icontains=search)
                | Q(description__icontains=search)
                | Q(tags__icontains=search)
            )
        if params.get("category"):
            qs = qs.filter(category_id=params["category"])
        if params.get("status"):
            qs = qs.filter(status=params["status"])
        if params.get("classification"):
            qs = qs.filter(classification=params["classification"])
        if params.get("archive_type"):
            qs = qs.filter(archive_type=params["archive_type"])
        if params.get("unit"):
            qs = qs.filter(unit__icontains=params["unit"])
        if params.get("year"):
            qs = qs.filter(tanggal_arsip__year=params["year"])
        ordering = params.get("ordering", "-created_at")
        allowed = {
            "-created_at",
            "created_at",
            "title",
            "-title",
            "tanggal_arsip",
            "-tanggal_arsip",
            "retention_expiry",
            "-retention_expiry",
            "views_count",
            "-views_count",
        }
        return qs.order_by(ordering if ordering in allowed else "-created_at")

    def get_serializer_class(self):
        if self.action == "list":
            return ArchiveListSerializer
        return ArchiveSerializer

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        Archive.objects.filter(pk=instance.pk).update(views_count=instance.views_count + 1)
        log_action(request.user, AuditLog.Action.VIEW, instance,
                   f"Melihat arsip {instance.kode_arsip}", request)
        serializer = self.get_serializer(instance)
        return Response(serializer.data)

    def perform_create(self, serializer):
        obj = serializer.save()
        log_action(self.request.user, AuditLog.Action.CREATE, obj, f"Tambah arsip {obj.kode_arsip}", self.request)

    def perform_update(self, serializer):
        obj = serializer.save()
        log_action(self.request.user, AuditLog.Action.UPDATE, obj, f"Ubah arsip {obj.kode_arsip}", self.request)

    def perform_destroy(self, instance):
        log_action(self.request.user, AuditLog.Action.DELETE, instance, f"Hapus arsip {instance.kode_arsip}", self.request)
        instance.delete()

    @extend_schema(
        tags=["Arsip"],
        summary="Unggah berkas digital",
        description="Unggah satu berkas untuk arsip. Checksum SHA-256 dihitung otomatis.",
        request=inline_serializer(
            name="ArchiveFileUpload",
            fields={"file": serializers.FileField()},
        ),
        responses={201: ArchiveFileSerializer},
        examples=[
            OpenApiExample(
                "Contoh response 201",
                response_only=True,
                status_codes=["201"],
                value={
                    "id": 5,
                    "original_name": "sk-45-2026.pdf",
                    "size": 284133,
                    "size_display": "277.5 KB",
                    "content_type": "application/pdf",
                    "checksum": "9f2c1d7ab54e8f0c3c1b9a6d4e2f7c8b1a3d5e7f9b0c2d4e6f8a1b3c5d7e9f01",
                    "uploaded_by": 2,
                    "uploaded_by_name": "Rina Arsiparis",
                    "uploaded_at": "2026-12-04T10:40:00+07:00",
                    "download_url": "/api/archives/12/download/?file_id=5",
                },
            )
        ],
    )
    @action(detail=True, methods=["post"], url_path="upload", parser_classes=[MultiPartParser])
    def upload_file(self, request, pk=None):
        archive = self.get_object()
        uploaded = request.FILES.get("file")
        if not uploaded:
            return Response({"detail": "Berkas wajib diunggah pada field 'file'."}, status=400)
        checksum = sha256_of_uploaded_file(uploaded)
        archive_file = ArchiveFile.objects.create(
            archive=archive,
            file=uploaded,
            original_name=uploaded.name,
            size=uploaded.size,
            content_type=uploaded.content_type or "",
            checksum=checksum,
            uploaded_by=request.user,
        )
        if not archive.is_digital:
            archive.is_digital = True
            archive.save(update_fields=["is_digital", "updated_at"])
        log_action(
            request.user,
            AuditLog.Action.UPLOAD,
            archive,
            f"Unggah berkas {uploaded.name} ({checksum[:12]}...)",
            request,
        )
        return Response(ArchiveFileSerializer(archive_file).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        tags=["Arsip"],
        summary="Unduh berkas digital",
        parameters=[OpenApiParameter("file_id", int, required=True, description="ID berkas")],
        responses={200: OpenApiResponse(response=OpenApiTypes.BINARY, description="Isi berkas")},
    )
    @action(detail=True, methods=["get"], url_path="download")
    def download(self, request, pk=None):
        archive = self.get_object()
        file_id = request.query_params.get("file_id")
        qs = archive.files.all()
        if file_id:
            qs = qs.filter(pk=file_id)
        archive_file = qs.first()
        if not archive_file:
            return Response({"detail": "Berkas tidak ditemukan."}, status=404)
        log_action(request.user, AuditLog.Action.DOWNLOAD, archive, f"Unduh {archive_file.original_name}", request)
        return FileResponse(
            archive_file.file.open("rb"),
            as_attachment=True,
            filename=archive_file.original_name,
        )

    @extend_schema(
        tags=["Arsip"],
        summary="Verifikasi checksum berkas",
        parameters=[OpenApiParameter("file_id", int, required=True, description="ID berkas")],
        responses={200: OpenApiResponse(description="Hasil verifikasi SHA-256")},
        examples=[
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value={
                    "file_id": 5,
                    "original_name": "sk-45-2026.pdf",
                    "checksum_tersimpan": "9f2c1d7ab54e8f0c3c1b9a6d4e2f7c8b1a3d5e7f9b0c2d4e6f8a1b3c5d7e9f01",
                    "checksum_terhitung": "9f2c1d7ab54e8f0c3c1b9a6d4e2f7c8b1a3d5e7f9b0c2d4e6f8a1b3c5d7e9f01",
                    "valid": True,
                },
            )
        ],
    )
    @action(detail=True, methods=["get"], url_path="verify")
    def verify_checksum(self, request, pk=None):
        archive = self.get_object()
        file_id = request.query_params.get("file_id")
        archive_file = archive.files.filter(pk=file_id).first() if file_id else archive.files.first()
        if not archive_file:
            return Response({"detail": "Berkas tidak ditemukan."}, status=404)
        archive_file.file.open("rb")
        actual = sha256_of_uploaded_file(archive_file.file)
        archive_file.file.close()
        return Response(
            {
                "file_id": archive_file.pk,
                "original_name": archive_file.original_name,
                "checksum_tersimpan": archive_file.checksum,
                "checksum_terhitung": actual,
                "valid": actual == archive_file.checksum,
            }
        )


@extend_schema_view(
    list=extend_schema(
        tags=["Peminjaman"],
        summary="Daftar peminjaman",
        parameters=[
            OpenApiParameter("status", str, description="pending|approved|rejected|returned|overdue"),
            OpenApiParameter("search", str, description="Cari nama peminjam atau judul arsip"),
        ],
        responses={200: OpenApiResponse(description="Daftar peminjaman terpaginasi")},
        examples=[
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value=_paged(
                    [
                        {
                            "id": 7,
                            "archive": 12,
                            "archive_kode": "ARS-2026-00012",
                            "archive_title": "Surat Keputusan Kepala Dinas Nomor 45 Tahun 2026",
                            "borrower": 3,
                            "borrower_name": "Rina Arsiparis",
                            "purpose": "Verifikasi data kepegawaian untuk audit internal.",
                            "start_date": "2026-12-01",
                            "due_date": "2026-12-08",
                            "status": "approved",
                            "status_label": "Disetujui",
                            "approved_by": 2,
                            "approved_by_name": "Arsiparis Utama",
                            "approved_at": "2026-12-01T10:05:00+07:00",
                            "rejection_reason": "",
                            "returned_at": None,
                            "is_overdue": False,
                            "days_overdue": 0,
                            "created_at": "2026-12-01T09:50:00+07:00",
                            "updated_at": "2026-12-01T10:05:00+07:00",
                        }
                    ],
                    count=9,
                ),
            )
        ],
    ),
    create=extend_schema(
        tags=["Peminjaman"],
        summary="Ajukan peminjaman arsip",
        request=LoanSerializer,
        responses={201: LoanSerializer},
        examples=[
            OpenApiExample(
                "Contoh request",
                request_only=True,
                value={
                    "archive": 12,
                    "purpose": "Verifikasi data kepegawaian untuk audit internal.",
                    "start_date": "2026-12-01",
                    "due_date": "2026-12-08",
                },
            ),
            OpenApiExample(
                "Contoh response 201",
                response_only=True,
                status_codes=["201"],
                value={
                    "id": 7,
                    "archive": 12,
                    "archive_kode": "ARS-2026-00012",
                    "archive_title": "Surat Keputusan Kepala Dinas Nomor 45 Tahun 2026",
                    "borrower": 3,
                    "borrower_name": "Rina Arsiparis",
                    "purpose": "Verifikasi data kepegawaian untuk audit internal.",
                    "start_date": "2026-12-01",
                    "due_date": "2026-12-08",
                    "status": "pending",
                    "status_label": "Menunggu",
                    "approved_by": None,
                    "approved_by_name": None,
                    "approved_at": None,
                    "rejection_reason": "",
                    "returned_at": None,
                    "is_overdue": False,
                    "days_overdue": 0,
                    "created_at": "2026-12-01T09:50:00+07:00",
                    "updated_at": "2026-12-01T09:50:00+07:00",
                },
            ),
        ],
    ),
    retrieve=extend_schema(
        tags=["Peminjaman"],
        summary="Detail peminjaman",
        responses={200: LoanSerializer},
        examples=[
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value={
                    "id": 7,
                    "archive": 12,
                    "archive_kode": "ARS-2026-00012",
                    "archive_title": "Surat Keputusan Kepala Dinas Nomor 45 Tahun 2026",
                    "borrower": 3,
                    "borrower_name": "Rina Arsiparis",
                    "purpose": "Verifikasi data kepegawaian untuk audit internal.",
                    "start_date": "2026-12-01",
                    "due_date": "2026-12-08",
                    "status": "approved",
                    "status_label": "Disetujui",
                    "approved_by": 2,
                    "approved_by_name": "Arsiparis Utama",
                    "approved_at": "2026-12-01T10:05:00+07:00",
                    "rejection_reason": "",
                    "returned_at": None,
                    "is_overdue": False,
                    "days_overdue": 0,
                    "created_at": "2026-12-01T09:50:00+07:00",
                    "updated_at": "2026-12-01T10:05:00+07:00",
                },
            )
        ],
    ),
)
class LoanViewSet(viewsets.ModelViewSet):
    serializer_class = LoanSerializer
    pagination_class = StandardPagination
    http_method_names = ["get", "post", "head", "options"]
    queryset = Loan.objects.all()

    def get_queryset(self):
        refresh_overdue_loans()
        qs = Loan.objects.select_related("archive", "borrower", "approved_by").all()
        params = self.request.query_params
        if params.get("status"):
            qs = qs.filter(status=params["status"])
        if params.get("search"):
            qs = qs.filter(
                Q(borrower__full_name__icontains=params["search"])
                | Q(borrower__username__icontains=params["search"])
                | Q(archive__title__icontains=params["search"])
            )
        if not self.request.user.is_archivist:
            qs = qs.filter(borrower=self.request.user)
        return qs.order_by("-created_at")

    def perform_create(self, serializer):
        loan = serializer.save()
        log_action(self.request.user, AuditLog.Action.CREATE, loan, f"Ajukan pinjam {loan.archive.kode_arsip}", self.request)
        for admin in User.objects.filter(role=User.Role.ADMIN, is_active=True):
            Notification.objects.create(
                user=admin,
                title="Pengajuan peminjaman baru",
                message=f"{loan.borrower.display_name} mengajukan peminjaman {loan.archive.kode_arsip}.",
                link=f"/loans/{loan.pk}/",
            )

    @extend_schema(
        tags=["Peminjaman"],
        summary="Setujui peminjaman",
        request=None,
        responses={200: LoanSerializer},
        examples=[
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value={
                    "id": 7,
                    "archive": 12,
                    "archive_kode": "ARS-2026-00012",
                    "archive_title": "Surat Keputusan Kepala Dinas Nomor 45 Tahun 2026",
                    "borrower": 3,
                    "borrower_name": "Rina Arsiparis",
                    "purpose": "Verifikasi data kepegawaian untuk audit internal.",
                    "start_date": "2026-12-01",
                    "due_date": "2026-12-08",
                    "status": "approved",
                    "status_label": "Disetujui",
                    "approved_by": 2,
                    "approved_by_name": "Arsiparis Utama",
                    "approved_at": "2026-12-01T10:05:00+07:00",
                    "rejection_reason": "",
                    "returned_at": None,
                    "is_overdue": False,
                    "days_overdue": 0,
                    "created_at": "2026-12-01T09:50:00+07:00",
                    "updated_at": "2026-12-01T10:05:00+07:00",
                },
            )
        ],
    )
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        if not request.user.is_archivist:
            return Response({"detail": "Hanya arsiparis yang dapat menyetujui."}, status=403)
        loan = self.get_object()
        if loan.status != Loan.Status.PENDING:
            return Response({"detail": "Hanya pengajuan berstatus menunggu yang dapat disetujui."}, status=400)
        loan.status = Loan.Status.APPROVED
        loan.approved_by = request.user
        loan.approved_at = timezone.now()
        loan.save(update_fields=["status", "approved_by", "approved_at", "updated_at"])
        Notification.objects.create(
            user=loan.borrower,
            title="Peminjaman disetujui",
            message=f"Peminjaman {loan.archive.kode_arsip} disetujui. Batas kembali {loan.due_date}.",
            link=f"/loans/{loan.pk}/",
        )
        log_action(request.user, AuditLog.Action.APPROVE, loan, f"Setujui pinjam {loan.archive.kode_arsip}", request)
        return Response(LoanSerializer(loan).data)

    @extend_schema(
        tags=["Peminjaman"],
        summary="Tolak peminjaman",
        request=inline_serializer(
            name="LoanRejectRequest",
            fields={"reason": serializers.CharField(required=False, allow_blank=True)},
        ),
        responses={200: LoanSerializer},
        examples=[
            OpenApiExample(
                "Contoh request",
                request_only=True,
                value={"reason": "Arsip sedang digunakan untuk audit eksternal."},
            ),
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value={
                    "id": 7,
                    "archive": 12,
                    "archive_kode": "ARS-2026-00012",
                    "archive_title": "Surat Keputusan Kepala Dinas Nomor 45 Tahun 2026",
                    "borrower": 3,
                    "borrower_name": "Rina Arsiparis",
                    "purpose": "Verifikasi data kepegawaian untuk audit internal.",
                    "start_date": "2026-12-01",
                    "due_date": "2026-12-08",
                    "status": "rejected",
                    "status_label": "Ditolak",
                    "approved_by": None,
                    "approved_by_name": None,
                    "approved_at": None,
                    "rejection_reason": "Arsip sedang digunakan untuk audit eksternal.",
                    "returned_at": None,
                    "is_overdue": False,
                    "days_overdue": 0,
                    "created_at": "2026-12-01T09:50:00+07:00",
                    "updated_at": "2026-12-01T10:10:00+07:00",
                },
            ),
        ],
    )
    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        if not request.user.is_archivist:
            return Response({"detail": "Hanya arsiparis yang dapat menolak."}, status=403)
        loan = self.get_object()
        if loan.status != Loan.Status.PENDING:
            return Response({"detail": "Hanya pengajuan berstatus menunggu yang dapat ditolak."}, status=400)
        loan.status = Loan.Status.REJECTED
        loan.rejection_reason = (request.data or {}).get("reason", "")
        loan.save(update_fields=["status", "rejection_reason", "updated_at"])
        Notification.objects.create(
            user=loan.borrower,
            title="Peminjaman ditolak",
            message=f"Peminjaman {loan.archive.kode_arsip} ditolak. {loan.rejection_reason}".strip(),
            link=f"/loans/{loan.pk}/",
        )
        log_action(request.user, AuditLog.Action.REJECT, loan, f"Tolak pinjam {loan.archive.kode_arsip}", request)
        return Response(LoanSerializer(loan).data)

    @extend_schema(
        tags=["Peminjaman"],
        summary="Kembalikan arsip",
        request=None,
        responses={200: LoanSerializer},
        examples=[
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value={
                    "id": 7,
                    "archive": 12,
                    "archive_kode": "ARS-2026-00012",
                    "archive_title": "Surat Keputusan Kepala Dinas Nomor 45 Tahun 2026",
                    "borrower": 3,
                    "borrower_name": "Rina Arsiparis",
                    "purpose": "Verifikasi data kepegawaian untuk audit internal.",
                    "start_date": "2026-12-01",
                    "due_date": "2026-12-08",
                    "status": "returned",
                    "status_label": "Dikembalikan",
                    "approved_by": 2,
                    "approved_by_name": "Arsiparis Utama",
                    "approved_at": "2026-12-01T10:05:00+07:00",
                    "rejection_reason": "",
                    "returned_at": "2026-12-05T14:00:00+07:00",
                    "is_overdue": False,
                    "days_overdue": 0,
                    "created_at": "2026-12-01T09:50:00+07:00",
                    "updated_at": "2026-12-05T14:00:00+07:00",
                },
            )
        ],
    )
    @action(detail=True, methods=["post"], url_path="return")
    def return_archive(self, request, pk=None):
        loan = self.get_object()
        if request.user != loan.borrower and not request.user.is_archivist:
            return Response({"detail": "Anda tidak berhak mengembalikan peminjaman ini."}, status=403)
        if loan.status not in {Loan.Status.APPROVED, Loan.Status.OVERDUE}:
            return Response({"detail": "Peminjaman belum disetujui atau sudah dikembalikan."}, status=400)
        loan.status = Loan.Status.RETURNED
        loan.returned_at = timezone.now()
        loan.save(update_fields=["status", "returned_at", "updated_at"])
        log_action(request.user, AuditLog.Action.RETURN, loan, f"Kembalikan {loan.archive.kode_arsip}", request)
        return Response(LoanSerializer(loan).data)

    @extend_schema(
        tags=["Peminjaman"],
        summary="Perbarui status peminjaman terlambat",
        request=None,
        responses={200: OpenApiResponse(description="Jumlah peminjaman yang ditandai terlambat")},
        examples=[
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value={"updated": 2, "message": "2 peminjaman ditandai terlambat."},
            )
        ],
    )
    @action(detail=False, methods=["post"], url_path="refresh-overdue")
    def refresh_overdue(self, request):
        updated = refresh_overdue_loans()
        return Response({"updated": updated, "message": f"{updated} peminjaman ditandai terlambat."})


def refresh_overdue_loans() -> int:
    today = timezone.localdate()
    return Loan.objects.filter(status=Loan.Status.APPROVED, due_date__lt=today).update(
        status=Loan.Status.OVERDUE
    )


@extend_schema_view(
    retrieve=extend_schema(
        tags=["Retensi"],
        summary="Detail jadwal retensi",
        responses={200: RetentionScheduleSerializer},
        examples=[
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value={
                    "id": 2,
                    "category": 3,
                    "category_name": "Surat Keputusan",
                    "category_code": "SK",
                    "active_years": 5,
                    "inactive_years": 5,
                    "total_years": 10,
                    "description": "Berdasarkan JRA instansi tahun 2025.",
                    "updated_at": "2026-11-10T11:00:00+07:00",
                },
            )
        ],
    ),
    partial_update=extend_schema(
        tags=["Retensi"],
        summary="Ubah jadwal retensi",
        request=RetentionScheduleSerializer,
        responses={200: RetentionScheduleSerializer},
        examples=[
            OpenApiExample(
                "Contoh request",
                request_only=True,
                value={
                    "active_years": 6,
                    "inactive_years": 4,
                    "description": "Revisi JRA 2026.",
                },
            ),
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value={
                    "id": 2,
                    "category": 3,
                    "category_name": "Surat Keputusan",
                    "category_code": "SK",
                    "active_years": 6,
                    "inactive_years": 4,
                    "total_years": 10,
                    "description": "Revisi JRA 2026.",
                    "updated_at": "2026-12-04T11:15:00+07:00",
                },
            ),
        ],
    ),
    destroy=extend_schema(
        tags=["Retensi"],
        summary="Hapus jadwal retensi",
        responses={204: OpenApiResponse(description="Jadwal retensi dihapus")},
    ),
)
class RetentionScheduleViewSet(viewsets.ModelViewSet):
    queryset = RetentionSchedule.objects.select_related("category").all()
    serializer_class = RetentionScheduleSerializer
    permission_classes = [IsArchivistOrReadOnly]
    pagination_class = StandardPagination
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    @extend_schema(
        tags=["Retensi"],
        summary="Daftar jadwal retensi",
        responses={200: OpenApiResponse(description="Daftar jadwal retensi")},
        examples=[
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value=_paged(
                    [
                        {
                            "id": 2,
                            "category": 3,
                            "category_name": "Surat Keputusan",
                            "category_code": "SK",
                            "active_years": 5,
                            "inactive_years": 5,
                            "total_years": 10,
                            "description": "Berdasarkan JRA instansi tahun 2025.",
                            "updated_at": "2026-11-10T11:00:00+07:00",
                        }
                    ],
                    count=4,
                ),
            )
        ],
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    @extend_schema(
        tags=["Retensi"],
        summary="Tambah jadwal retensi",
        request=RetentionScheduleSerializer,
        responses={201: RetentionScheduleSerializer},
        examples=[
            OpenApiExample(
                "Contoh request",
                request_only=True,
                value={
                    "category": 3,
                    "active_years": 5,
                    "inactive_years": 5,
                    "description": "Berdasarkan JRA instansi tahun 2025.",
                },
            ),
            OpenApiExample(
                "Contoh response 201",
                response_only=True,
                status_codes=["201"],
                value={
                    "id": 2,
                    "category": 3,
                    "category_name": "Surat Keputusan",
                    "category_code": "SK",
                    "active_years": 5,
                    "inactive_years": 5,
                    "total_years": 10,
                    "description": "Berdasarkan JRA instansi tahun 2025.",
                    "updated_at": "2026-12-04T10:45:00+07:00",
                },
            ),
        ],
    )
    def create(self, request, *args, **kwargs):
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        obj = serializer.save()
        log_action(self.request.user, AuditLog.Action.CREATE, obj, f"Tambah retensi {obj.category.code}", self.request)


class RetentionDueView(APIView):
    @extend_schema(
        tags=["Retensi"],
        summary="Arsip yang siap dimusnahkan",
        description="Arsip yang tanggal jatuh tempo retensinya sudah lewat atau kurang dari 90 hari.",
        parameters=[OpenApiParameter("within_days", int, description="Ambang hari (default 90)")],
        responses={200: OpenApiResponse(description="Daftar arsip siap pemusnahan")},
        examples=[
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value={
                    "total": 1,
                    "within_days": 90,
                    "items": [
                        {
                            "id": 4,
                            "kode_arsip": "ARS-2020-00004",
                            "title": "Laporan Keuangan Triwulan I 2020",
                            "category": "Laporan",
                            "retention_expiry": "2026-12-20",
                            "days_until_expiry": 16,
                            "status": "inactive",
                        }
                    ],
                },
            )
        ],
    )
    def get(self, request):
        try:
            within = int(request.query_params.get("within_days", 90))
        except ValueError:
            within = 90
        limit = timezone.localdate() + dt.timedelta(days=within)
        qs = (
            Archive.objects.select_related("category")
            .filter(retention_expiry__lte=limit)
            .exclude(status=Archive.Status.DESTROYED)
            .order_by("retention_expiry")
        )
        items = [
            {
                "id": a.pk,
                "kode_arsip": a.kode_arsip,
                "title": a.title,
                "category": a.category.name,
                "retention_expiry": a.retention_expiry,
                "days_until_expiry": a.days_until_expiry,
                "status": a.status,
            }
            for a in qs[:200]
        ]
        return Response({"total": qs.count(), "within_days": within, "items": items})


class AuditLogViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = AuditLog.objects.select_related("user").all()
    serializer_class = AuditLogSerializer
    permission_classes = [IsAdminRole]
    pagination_class = StandardPagination

    @extend_schema(
        tags=["Audit"],
        summary="Daftar jejak audit",
        parameters=[
            OpenApiParameter("action", str, description="login|create|update|delete|upload|download|approve|reject|return|export"),
            OpenApiParameter("search", str, description="Cari deskripsi/nama pengguna"),
        ],
        responses={200: OpenApiResponse(description="Daftar audit terpaginasi")},
        examples=[
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value=_paged(
                    [
                        {
                            "id": 91,
                            "user": 2,
                            "user_name": "Rina Arsiparis",
                            "action": "upload",
                            "action_label": "Unggah",
                            "object_type": "Archive",
                            "object_id": "12",
                            "description": "Unggah berkas sk-45-2026.pdf (9f2c1d7ab54e...)",
                            "ip_address": "10.10.1.24",
                            "created_at": "2026-12-04T09:15:00+07:00",
                        }
                    ],
                    count=310,
                ),
            )
        ],
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def get_queryset(self):
        qs = super().get_queryset()
        action_value = self.request.query_params.get("action")
        if action_value:
            qs = qs.filter(action=action_value)
        search = self.request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(description__icontains=search)
                | Q(user__full_name__icontains=search)
                | Q(user__username__icontains=search)
            )
        return qs


class DashboardView(APIView):
    @extend_schema(
        tags=["Dashboard"],
        summary="Statistik dashboard",
        responses={200: OpenApiResponse(description="Ringkasan statistik arsip")},
        examples=[
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value={
                    "total_archives": 128,
                    "total_files": 74,
                    "storage_bytes": 184320000,
                    "storage_display": "175.8 MB",
                    "total_categories": 12,
                    "total_users": 6,
                    "by_status": {"draft": 3, "active": 108, "inactive": 15, "destroyed": 2},
                    "by_classification": {"public": 40, "internal": 62, "confidential": 22, "secret": 4},
                    "by_category": [
                        {"code": "SK", "name": "Surat Keputusan", "count": 34},
                        {"code": "LP", "name": "Laporan", "count": 27},
                    ],
                    "loans": {"pending": 4, "approved": 2, "overdue": 1, "returned": 18},
                    "due_for_disposal": 3,
                    "monthly_trend": [
                        {"month": "2026-07", "count": 12},
                        {"month": "2026-08", "count": 19},
                        {"month": "2026-09", "count": 24},
                        {"month": "2026-10", "count": 21},
                        {"month": "2026-11", "count": 31},
                        {"month": "2026-12", "count": 21},
                    ],
                    "recent_archives": [
                        {
                            "id": 12,
                            "kode_arsip": "ARS-2026-00012",
                            "title": "Surat Keputusan Kepala Dinas Nomor 45 Tahun 2026",
                            "category_name": "Surat Keputusan",
                            "status_label": "Aktif",
                            "created_at": "2026-11-21T09:10:00+07:00",
                        }
                    ],
                },
            )
        ],
    )
    def get(self, request):
        refresh_overdue_loans()
        archives = Archive.objects.all()
        total_bytes = ArchiveFile.objects.aggregate(total=Sum("size"))["total"] or 0
        six_months_ago = timezone.localdate().replace(day=1) - dt.timedelta(days=150)

        trend = []
        for i in range(5, -1, -1):
            month_start = (timezone.localdate().replace(day=1) - dt.timedelta(days=i * 30)).replace(day=1)
            month_end = (month_start + dt.timedelta(days=32)).replace(day=1)
            trend.append(
                {
                    "month": month_start.strftime("%Y-%m"),
                    "count": archives.filter(
                        tanggal_arsip__gte=month_start, tanggal_arsip__lt=month_end
                    ).count(),
                }
            )

        by_status = {row["status"]: row["count"] for row in archives.values("status").annotate(count=Count("id"))}
        by_classification = {
            row["classification"]: row["count"]
            for row in archives.values("classification").annotate(count=Count("id"))
        }
        by_category = [
            {"code": row["category__code"], "name": row["category__name"], "count": row["count"]}
            for row in archives.values("category__code", "category__name")
            .annotate(count=Count("id"))
            .order_by("-count")[:8]
        ]
        loans = {row["status"]: row["count"] for row in Loan.objects.values("status").annotate(count=Count("id"))}

        recent = archives.select_related("category").order_by("-created_at")[:5]
        return Response(
            {
                "total_archives": archives.count(),
                "total_files": ArchiveFile.objects.count(),
                "storage_bytes": total_bytes,
                "storage_display": _human_size(total_bytes),
                "total_categories": Category.objects.count(),
                "total_users": User.objects.count(),
                "by_status": by_status,
                "by_classification": by_classification,
                "by_category": by_category,
                "loans": {
                    "pending": loans.get(Loan.Status.PENDING, 0),
                    "approved": loans.get(Loan.Status.APPROVED, 0),
                    "overdue": loans.get(Loan.Status.OVERDUE, 0),
                    "returned": loans.get(Loan.Status.RETURNED, 0),
                },
                "due_for_disposal": archives.filter(
                    retention_expiry__lte=timezone.localdate()
                ).exclude(status=Archive.Status.DESTROYED).count(),
                "monthly_trend": trend,
                "recent_archives": [
                    {
                        "id": a.pk,
                        "kode_arsip": a.kode_arsip,
                        "title": a.title,
                        "category_name": a.category.name,
                        "status_label": a.get_status_display(),
                        "created_at": a.created_at,
                    }
                    for a in recent
                ],
            }
        )


def _human_size(size: float) -> str:
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


class ReportExportView(APIView):
    @extend_schema(
        tags=["Dashboard"],
        summary="Ekspor laporan arsip (CSV)",
        parameters=ARCHIVE_PARAMS,
        responses={200: OpenApiResponse(response=OpenApiTypes.BINARY, description="Berkas CSV")},
        examples=[
            OpenApiExample(
                "Contoh isi CSV",
                response_only=True,
                value=(
                    "kode_arsip,judul,kategori,jenis,klasifikasi,status,unit,tanggal_arsip,"
                    "retensi_berakhir,dibuat\n"
                    "ARS-2026-00012,Surat Keputusan Kepala Dinas Nomor 45 Tahun 2026,"
                    "Surat Keputusan,Dokumen,Terbatas,Aktif,Sekretariat,2026-11-20,2031-11-20,2026-11-21\n"
                ),
            )
        ],
    )
    def get(self, request):
        qs = Archive.objects.select_related("category").all()
        if request.query_params.get("category"):
            qs = qs.filter(category_id=request.query_params["category"])
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        if request.query_params.get("classification"):
            qs = qs.filter(classification=request.query_params["classification"])

        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="laporan-arsip.csv"'
        writer = csv.writer(response)
        writer.writerow(
            [
                "kode_arsip",
                "judul",
                "kategori",
                "jenis",
                "klasifikasi",
                "status",
                "unit",
                "tanggal_arsip",
                "retensi_berakhir",
                "dibuat",
            ]
        )
        for a in qs.iterator():
            writer.writerow(
                [
                    a.kode_arsip,
                    a.title,
                    a.category.name,
                    a.get_archive_type_display(),
                    a.get_classification_display(),
                    a.get_status_display(),
                    a.unit,
                    a.tanggal_arsip,
                    a.retention_expiry,
                    a.created_at.date(),
                ]
            )
        log_action(request.user, AuditLog.Action.EXPORT, None, "Ekspor laporan arsip CSV", request, "Archive", "-")
        return response


@extend_schema_view(
    retrieve=extend_schema(
        tags=["Notifikasi"],
        summary="Detail notifikasi",
        responses={200: NotificationSerializer},
        examples=[
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value={
                    "id": 21,
                    "title": "Peminjaman disetujui",
                    "message": "Peminjaman ARS-2026-00012 disetujui. Batas kembali 2026-12-08.",
                    "link": "/loans/7/",
                    "is_read": False,
                    "created_at": "2026-12-01T10:05:00+07:00",
                },
            )
        ],
    ),
)
class NotificationViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = NotificationSerializer
    pagination_class = StandardPagination

    def get_queryset(self):
        return Notification.objects.filter(user=self.request.user).order_by("-created_at")

    @extend_schema(
        tags=["Notifikasi"],
        summary="Daftar notifikasi saya",
        parameters=[OpenApiParameter("unread", bool, description="Hanya yang belum dibaca")],
        responses={200: OpenApiResponse(description="Daftar notifikasi")},
        examples=[
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value=_paged(
                    [
                        {
                            "id": 21,
                            "title": "Peminjaman disetujui",
                            "message": "Peminjaman ARS-2026-00012 disetujui. Batas kembali 2026-12-08.",
                            "link": "/loans/7/",
                            "is_read": False,
                            "created_at": "2026-12-01T10:05:00+07:00",
                        }
                    ],
                    count=3,
                ),
            )
        ],
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    @extend_schema(
        tags=["Notifikasi"],
        summary="Tandai notifikasi sudah dibaca",
        request=None,
        responses={200: NotificationSerializer},
    )
    @action(detail=True, methods=["post"])
    def read(self, request, pk=None):
        notif = self.get_object()
        notif.is_read = True
        notif.save(update_fields=["is_read"])
        return Response(NotificationSerializer(notif).data)

    @extend_schema(
        tags=["Notifikasi"],
        summary="Tandai semua notifikasi sudah dibaca",
        request=None,
        responses={200: OpenApiResponse(description="Jumlah notifikasi yang diperbarui")},
        examples=[
            OpenApiExample(
                "Contoh response 200",
                response_only=True,
                value={"updated": 3, "message": "3 notifikasi ditandai sudah dibaca."},
            )
        ],
    )
    @action(detail=False, methods=["post"], url_path="read-all")
    def read_all(self, request):
        updated = self.get_queryset().filter(is_read=False).update(is_read=True)
        return Response({"updated": updated, "message": f"{updated} notifikasi ditandai sudah dibaca."})


@extend_schema(
    tags=["Sistem"],
    summary="Health check",
    auth=[],
    responses={200: OpenApiResponse(description="Status layanan dan database")},
    examples=[
        OpenApiExample(
            "Contoh response 200",
            response_only=True,
            value={
                "status": "ok",
                "database": "ok",
                "version": "1.0.0",
                "time": "2026-12-04T10:50:00+07:00",
            },
        )
    ],
)
@api_view(["GET"])
@permission_classes([AllowAny])
def health_check(request):
    db_status = "ok"
    try:
        connection.ensure_connection()
    except Exception:  # pragma: no cover - hanya saat DB mati
        db_status = "error"
    return Response(
        {
            "status": "ok" if db_status == "ok" else "degraded",
            "database": db_status,
            "version": "1.0.0",
            "time": timezone.now(),
        },
        status=200 if db_status == "ok" else 503,
    )