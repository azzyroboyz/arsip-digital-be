from django.contrib.auth import authenticate, get_user_model
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from core.models import (
    Archive,
    ArchiveFile,
    AuditLog,
    Category,
    Loan,
    Notification,
    RetentionSchedule,
)

User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    display_name = serializers.CharField(read_only=True)
    role_label = serializers.CharField(source="get_role_display", read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "full_name",
            "display_name",
            "role",
            "role_label",
            "unit",
            "phone",
            "is_active",
            "date_joined",
        ]
        read_only_fields = ["id", "date_joined"]


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8, style={"input_type": "password"})

    class Meta:
        model = User
        fields = ["username", "email", "full_name", "unit", "phone", "password"]

    def validate_username(self, value):
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("Username sudah dipakai.")
        return value

    def create(self, validated_data):
        password = validated_data.pop("password")
        user = User(**validated_data, role=User.Role.STAFF)
        user.set_password(password)
        user.save()
        return user


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True, style={"input_type": "password"})

    def validate(self, attrs):
        user = authenticate(username=attrs["username"], password=attrs["password"])
        if not user:
            raise serializers.ValidationError("Username atau password salah.")
        if not user.is_active:
            raise serializers.ValidationError("Akun tidak aktif.")
        attrs["user"] = user
        return attrs


class CategorySerializer(serializers.ModelSerializer):
    parent_name = serializers.CharField(source="parent.name", read_only=True, default=None)
    full_path = serializers.CharField(read_only=True)
    archive_count = serializers.IntegerField(read_only=True, required=False)
    children_count = serializers.IntegerField(read_only=True, required=False)

    class Meta:
        model = Category
        fields = [
            "id",
            "name",
            "code",
            "parent",
            "parent_name",
            "full_path",
            "description",
            "archive_count",
            "children_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_code(self, value):
        qs = Category.objects.filter(code__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("Kode kategori sudah dipakai.")
        return value.upper()

    def validate_parent(self, value):
        if value and self.instance and value.pk == self.instance.pk:
            raise serializers.ValidationError("Kategori tidak boleh menjadi induk dirinya sendiri.")
        return value


class RetentionScheduleSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)
    category_code = serializers.CharField(source="category.code", read_only=True)
    total_years = serializers.IntegerField(read_only=True)

    class Meta:
        model = RetentionSchedule
        fields = [
            "id",
            "category",
            "category_name",
            "category_code",
            "active_years",
            "inactive_years",
            "total_years",
            "description",
            "updated_at",
        ]
        read_only_fields = ["id", "updated_at"]


class ArchiveFileSerializer(serializers.ModelSerializer):
    size_display = serializers.CharField(read_only=True)
    uploaded_by_name = serializers.CharField(source="uploaded_by.display_name", read_only=True, default=None)
    download_url = serializers.SerializerMethodField()

    class Meta:
        model = ArchiveFile
        fields = [
            "id",
            "original_name",
            "size",
            "size_display",
            "content_type",
            "checksum",
            "uploaded_by",
            "uploaded_by_name",
            "uploaded_at",
            "download_url",
        ]
        read_only_fields = fields

    @extend_schema_field(str)
    def get_download_url(self, obj):
        return f"/api/archives/{obj.archive_id}/download/?file_id={obj.pk}"


class ArchiveSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)
    category_code = serializers.CharField(source="category.code", read_only=True)
    created_by_name = serializers.CharField(source="created_by.display_name", read_only=True, default=None)
    classification_label = serializers.CharField(source="get_classification_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    archive_type_label = serializers.CharField(source="get_archive_type_display", read_only=True)
    files = ArchiveFileSerializer(many=True, read_only=True)
    file_count = serializers.IntegerField(read_only=True, required=False)
    is_due_for_disposal = serializers.BooleanField(read_only=True)
    days_until_expiry = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta:
        model = Archive
        fields = [
            "id",
            "kode_arsip",
            "title",
            "description",
            "category",
            "category_name",
            "category_code",
            "archive_type",
            "archive_type_label",
            "classification",
            "classification_label",
            "status",
            "status_label",
            "unit",
            "lokasi_fisik",
            "tanggal_arsip",
            "retention_years",
            "retention_expiry",
            "is_digital",
            "tags",
            "views_count",
            "file_count",
            "files",
            "created_by",
            "created_by_name",
            "is_due_for_disposal",
            "days_until_expiry",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "kode_arsip",
            "views_count",
            "created_by",
            "retention_expiry",
            "created_at",
            "updated_at",
        ]

    def validate_retention_years(self, value):
        if value < 1 or value > 100:
            raise serializers.ValidationError("Masa retensi harus antara 1 dan 100 tahun.")
        return value

    def create(self, validated_data):
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            validated_data.setdefault("created_by", request.user)
        return super().create(validated_data)


class ArchiveListSerializer(serializers.ModelSerializer):
    """Versi ringkas untuk daftar arsip (lebih cepat, tanpa daftar berkas)."""

    category_name = serializers.CharField(source="category.name", read_only=True)
    classification_label = serializers.CharField(source="get_classification_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    archive_type_label = serializers.CharField(source="get_archive_type_display", read_only=True)
    file_count = serializers.IntegerField(read_only=True, required=False)

    class Meta:
        model = Archive
        fields = [
            "id",
            "kode_arsip",
            "title",
            "category",
            "category_name",
            "archive_type",
            "archive_type_label",
            "classification",
            "classification_label",
            "status",
            "status_label",
            "unit",
            "tanggal_arsip",
            "retention_expiry",
            "is_digital",
            "file_count",
            "views_count",
            "created_at",
        ]


class LoanSerializer(serializers.ModelSerializer):
    archive_kode = serializers.CharField(source="archive.kode_arsip", read_only=True)
    archive_title = serializers.CharField(source="archive.title", read_only=True)
    borrower_name = serializers.CharField(source="borrower.display_name", read_only=True)
    approved_by_name = serializers.CharField(source="approved_by.display_name", read_only=True, default=None)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    is_overdue = serializers.BooleanField(read_only=True)
    days_overdue = serializers.IntegerField(read_only=True)

    class Meta:
        model = Loan
        fields = [
            "id",
            "archive",
            "archive_kode",
            "archive_title",
            "borrower",
            "borrower_name",
            "purpose",
            "start_date",
            "due_date",
            "status",
            "status_label",
            "approved_by",
            "approved_by_name",
            "approved_at",
            "rejection_reason",
            "returned_at",
            "is_overdue",
            "days_overdue",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "borrower",
            "status",
            "approved_by",
            "approved_at",
            "rejection_reason",
            "returned_at",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        start = attrs.get("start_date") or getattr(self.instance, "start_date", None)
        due = attrs.get("due_date") or getattr(self.instance, "due_date", None)
        if start and due and due < start:
            raise serializers.ValidationError({"due_date": "Batas kembali tidak boleh sebelum tanggal pinjam."})
        return attrs

    def create(self, validated_data):
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            validated_data["borrower"] = request.user
        return super().create(validated_data)


class AuditLogSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source="user.display_name", read_only=True, default=None)
    action_label = serializers.CharField(source="get_action_display", read_only=True)

    class Meta:
        model = AuditLog
        fields = [
            "id",
            "user",
            "user_name",
            "action",
            "action_label",
            "object_type",
            "object_id",
            "description",
            "ip_address",
            "created_at",
        ]
        read_only_fields = fields


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ["id", "title", "message", "link", "is_read", "created_at"]
        read_only_fields = ["id", "created_at"]