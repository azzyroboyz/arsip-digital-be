"""Model domain Arsip Digital Instansi.

Sepuluh fitur inti:
1. Autentikasi & peran pengguna (User.role)
2. Kategori arsip bertingkat (Category.parent)
3. Arsip + metadata + klasifikasi keamanan (Archive)
4. Berkas digital + checksum SHA-256 (ArchiveFile)
5. Pencarian & filter lanjutan (dilakukan di views)
6. Peminjaman arsip & alur persetujuan (Loan)
7. Jadwal retensi & arsip siap pemusnahan (RetentionSchedule)
8. Jejak audit (AuditLog)
9. Statistik dashboard (dihitung di views)
10. Ekspor CSV & notifikasi (Notification)
"""
import datetime as dt

from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


def _add_years(value: dt.date, years: int) -> dt.date:
    """Tambahkan tahun dengan aman untuk tanggal 29 Februari."""
    try:
        return value.replace(year=value.year + years)
    except ValueError:
        return value.replace(year=value.year + years, day=28)


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "admin", "Administrator"
        ARCHIVIST = "archivist", "Arsiparis"
        STAFF = "staff", "Staf"

    full_name = models.CharField("nama lengkap", max_length=150, blank=True)
    role = models.CharField(
        "peran", max_length=20, choices=Role.choices, default=Role.STAFF
    )
    unit = models.CharField("unit kerja", max_length=120, blank=True)
    phone = models.CharField("telepon", max_length=30, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Pengguna"
        verbose_name_plural = "Pengguna"
        ordering = ["username"]

    def __str__(self) -> str:
        return self.full_name or self.username

    @property
    def display_name(self) -> str:
        return self.full_name or f"{self.first_name} {self.last_name}".strip() or self.username

    @property
    def is_admin_role(self) -> bool:
        return self.role == self.Role.ADMIN or self.is_superuser

    @property
    def is_archivist(self) -> bool:
        return self.role in {self.Role.ADMIN, self.Role.ARCHIVIST} or self.is_superuser


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField("dibuat", auto_now_add=True)
    updated_at = models.DateTimeField("diperbarui", auto_now=True)

    class Meta:
        abstract = True


class Category(TimeStampedModel):
    name = models.CharField("nama kategori", max_length=120)
    code = models.CharField("kode", max_length=30, unique=True)
    parent = models.ForeignKey(
        "self",
        verbose_name="induk",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="children",
    )
    description = models.TextField("deskripsi", blank=True)

    class Meta:
        verbose_name = "Kategori Arsip"
        verbose_name_plural = "Kategori Arsip"
        ordering = ["code"]

    def __str__(self) -> str:
        return f"{self.code} - {self.name}"

    @property
    def full_path(self) -> str:
        names = [self.name]
        node = self.parent
        guard = 0
        while node is not None and guard < 10:
            names.append(node.name)
            node = node.parent
            guard += 1
        return " / ".join(reversed(names))


class RetentionSchedule(TimeStampedModel):
    category = models.OneToOneField(
        Category,
        verbose_name="kategori",
        on_delete=models.CASCADE,
        related_name="retention",
    )
    active_years = models.PositiveIntegerField(
        "masa aktif (tahun)", default=5, validators=[MinValueValidator(1)]
    )
    inactive_years = models.PositiveIntegerField(
        "masa inaktif (tahun)", default=5, validators=[MinValueValidator(1)]
    )
    description = models.TextField("dasar hukum / keterangan", blank=True)

    class Meta:
        verbose_name = "Jadwal Retensi"
        verbose_name_plural = "Jadwal Retensi"
        ordering = ["category__code"]

    def __str__(self) -> str:
        return f"Retensi {self.category.code}"

    @property
    def total_years(self) -> int:
        return self.active_years + self.inactive_years


class Archive(TimeStampedModel):
    class ArchiveType(models.TextChoices):
        TEXT = "text", "Teks"
        DOCUMENT = "document", "Dokumen"
        IMAGE = "image", "Gambar"
        AUDIO = "audio", "Audio"
        VIDEO = "video", "Video"
        MAP = "map", "Peta"

    class Classification(models.TextChoices):
        PUBLIC = "public", "Terbuka"
        INTERNAL = "internal", "Terbatas"
        CONFIDENTIAL = "confidential", "Rahasia"
        SECRET = "secret", "Sangat Rahasia"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draf"
        ACTIVE = "active", "Aktif"
        INACTIVE = "inactive", "Inaktif"
        DESTROYED = "destroyed", "Dimusnahkan"

    kode_arsip = models.CharField("kode arsip", max_length=40, unique=True, blank=True)
    title = models.CharField("judul", max_length=255)
    description = models.TextField("deskripsi", blank=True)
    category = models.ForeignKey(
        Category,
        verbose_name="kategori",
        on_delete=models.PROTECT,
        related_name="archives",
    )
    archive_type = models.CharField(
        "jenis arsip", max_length=20, choices=ArchiveType.choices, default=ArchiveType.DOCUMENT
    )
    classification = models.CharField(
        "klasifikasi", max_length=20, choices=Classification.choices, default=Classification.INTERNAL
    )
    status = models.CharField(
        "status", max_length=20, choices=Status.choices, default=Status.ACTIVE
    )
    unit = models.CharField("unit kerja", max_length=120, blank=True)
    lokasi_fisik = models.CharField("lokasi fisik", max_length=150, blank=True)
    tanggal_arsip = models.DateField("tanggal arsip", default=timezone.localdate)
    retention_years = models.PositiveIntegerField(
        "masa retensi (tahun)", default=5, validators=[MinValueValidator(1)]
    )
    retention_expiry = models.DateField("jatuh tempo retensi", null=True, blank=True)
    is_digital = models.BooleanField("berkas digital", default=False)
    tags = models.CharField("tag", max_length=255, blank=True, help_text="Pisahkan dengan koma")
    views_count = models.PositiveIntegerField("jumlah dilihat", default=0)
    created_by = models.ForeignKey(
        User,
        verbose_name="dibuat oleh",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="archives_created",
    )

    class Meta:
        verbose_name = "Arsip"
        verbose_name_plural = "Arsip"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "classification"]),
            models.Index(fields=["retention_expiry"]),
        ]

    def __str__(self) -> str:
        return f"{self.kode_arsip} - {self.title}"

    def save(self, *args, **kwargs):
        if not self.kode_arsip:
            year = (self.tanggal_arsip or timezone.localdate()).year
            prefix = f"ARS-{year}-"
            last = (
                Archive.objects.filter(kode_arsip__startswith=prefix)
                .order_by("-kode_arsip")
                .values_list("kode_arsip", flat=True)
                .first()
            )
            sequence = int(last.split("-")[-1]) + 1 if last else 1
            self.kode_arsip = f"{prefix}{sequence:05d}"
        if self.tanggal_arsip and self.retention_years:
            self.retention_expiry = _add_years(self.tanggal_arsip, self.retention_years)
        super().save(*args, **kwargs)

    @property
    def is_due_for_disposal(self) -> bool:
        return bool(self.retention_expiry and self.retention_expiry <= timezone.localdate())

    @property
    def days_until_expiry(self):
        if not self.retention_expiry:
            return None
        return (self.retention_expiry - timezone.localdate()).days


class ArchiveFile(models.Model):
    archive = models.ForeignKey(
        Archive, verbose_name="arsip", on_delete=models.CASCADE, related_name="files"
    )
    file = models.FileField("berkas", upload_to="archives/%Y/%m/")
    original_name = models.CharField("nama asli", max_length=255)
    size = models.PositiveBigIntegerField("ukuran (byte)", default=0)
    content_type = models.CharField("tipe konten", max_length=100, blank=True)
    checksum = models.CharField("checksum SHA-256", max_length=64, blank=True)
    uploaded_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="files_uploaded"
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Berkas Arsip"
        verbose_name_plural = "Berkas Arsip"
        ordering = ["-uploaded_at"]

    def __str__(self) -> str:
        return self.original_name

    @property
    def size_display(self) -> str:
        size = float(self.size or 0)
        for unit in ["B", "KB", "MB", "GB"]:
            if size < 1024 or unit == "GB":
                return f"{size:.1f} {unit}"
            size /= 1024
        return f"{size:.1f} GB"


class Loan(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Menunggu"
        APPROVED = "approved", "Disetujui"
        REJECTED = "rejected", "Ditolak"
        RETURNED = "returned", "Dikembalikan"
        OVERDUE = "overdue", "Terlambat"

    archive = models.ForeignKey(
        Archive, verbose_name="arsip", on_delete=models.CASCADE, related_name="loans"
    )
    borrower = models.ForeignKey(
        User, verbose_name="peminjam", on_delete=models.CASCADE, related_name="loans"
    )
    purpose = models.TextField("keperluan")
    start_date = models.DateField("tanggal pinjam", default=timezone.localdate)
    due_date = models.DateField("batas kembali")
    status = models.CharField(
        "status", max_length=20, choices=Status.choices, default=Status.PENDING
    )
    approved_by = models.ForeignKey(
        User,
        verbose_name="disetujui oleh",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="loans_approved",
    )
    approved_at = models.DateTimeField("disetujui pada", null=True, blank=True)
    rejection_reason = models.TextField("alasan penolakan", blank=True)
    returned_at = models.DateTimeField("dikembalikan pada", null=True, blank=True)

    class Meta:
        verbose_name = "Peminjaman"
        verbose_name_plural = "Peminjaman"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Pinjam {self.archive.kode_arsip} oleh {self.borrower}"

    @property
    def is_overdue(self) -> bool:
        return self.status in {self.Status.APPROVED, self.Status.OVERDUE} and self.due_date < timezone.localdate()

    @property
    def days_overdue(self) -> int:
        if not self.is_overdue:
            return 0
        return (timezone.localdate() - self.due_date).days


class AuditLog(models.Model):
    class Action(models.TextChoices):
        LOGIN = "login", "Login"
        VIEW = "view", "Lihat"
        CREATE = "create", "Tambah"
        UPDATE = "update", "Ubah"
        DELETE = "delete", "Hapus"
        UPLOAD = "upload", "Unggah"
        DOWNLOAD = "download", "Unduh"
        APPROVE = "approve", "Setujui"
        REJECT = "reject", "Tolak"
        RETURN = "return", "Kembali"
        EXPORT = "export", "Ekspor"

    user = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_logs"
    )
    action = models.CharField("aksi", max_length=20, choices=Action.choices)
    object_type = models.CharField("tipe objek", max_length=50, blank=True)
    object_id = models.CharField("id objek", max_length=50, blank=True)
    description = models.TextField("deskripsi", blank=True)
    ip_address = models.GenericIPAddressField("alamat IP", null=True, blank=True)
    created_at = models.DateTimeField("waktu", auto_now_add=True)

    class Meta:
        verbose_name = "Jejak Audit"
        verbose_name_plural = "Jejak Audit"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.action} {self.object_type} #{self.object_id}"


class Notification(models.Model):
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="notifications"
    )
    title = models.CharField("judul", max_length=150)
    message = models.TextField("pesan")
    link = models.CharField("tautan", max_length=255, blank=True)
    is_read = models.BooleanField("dibaca", default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Notifikasi"
        verbose_name_plural = "Notifikasi"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.title