"""Perintah seed data demo Arsip Digital Instansi.

Pemakaian:
    python manage.py seed_data
    python manage.py seed_data --reset

Akun demo:
    admin / Admin12345!        (administrator)
    arsiparis / Arsip12345!    (arsiparis)
    staf / Staf12345!          (staf)
"""
import datetime as dt
import hashlib
import random

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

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

CATEGORIES = [
    ("TU", "Tata Usaha", None),
    ("SK", "Surat Keputusan", "TU"),
    ("ST", "Surat Tugas", "TU"),
    ("LP", "Laporan", None),
    ("KEU", "Keuangan", "LP"),
    ("KEG", "Laporan Kegiatan", "LP"),
    ("PEG", "Kepegawaian", None),
    ("DIK", "Diklat Pegawai", "PEG"),
    ("PERJ", "Perjanjian Kerja", None),
    ("ASET", "Pengelolaan Aset", None),
    ("FOTO", "Foto Kegiatan", None),
    ("PETA", "Peta & Tata Ruang", None),
]

RETENTION = {
    "SK": (5, 5, "JRA 2025: keputusan kepegawaian disimpan 10 tahun."),
    "ST": (3, 2, "JRA 2025: surat tugas disimpan 5 tahun."),
    "KEU": (10, 5, "JRA 2025: dokumen keuangan disimpan 15 tahun."),
    "KEG": (5, 5, "JRA 2025: laporan kegiatan disimpan 10 tahun."),
    "DIK": (5, 5, "JRA 2025: dokumen diklat disimpan 10 tahun."),
    "PERJ": (5, 10, "JRA 2025: perjanjian kerja disimpan 15 tahun."),
    "ASET": (5, 5, "JRA 2025: dokumen aset disimpan 10 tahun."),
    "FOTO": (2, 3, "JRA 2025: foto kegiatan disimpan 5 tahun."),
    "PETA": (10, 20, "JRA 2025: peta disimpan 30 tahun."),
    "LP": (5, 5, "JRA 2025: laporan disimpan 10 tahun."),
}

TITLES = {
    "SK": [
        "Surat Keputusan Kepala Dinas Nomor {n} Tahun 2026",
        "Keputusan Penetapan Tim Pengelola Arsip Digital",
        "Keputusan Penugasan Pejabat Pengelola Informasi",
        "Keputusan Pembentukan Tim Reformasi Birokrasi",
    ],
    "ST": [
        "Surat Tugas Perjalanan Dinas Pemeriksaan Arsip",
        "Surat Tugas Sosialisasi Kearsipan Daerah",
        "Surat Tugas Pendampingan Digitalisasi Arsip",
    ],
    "LP": [
        "Laporan Evaluasi Pengelolaan Arsip",
        "Laporan Bulanan Kearsipan",
        "Laporan Audit Internal Tata Kelola Arsip",
    ],
    "KEU": [
        "Laporan Realisasi Anggaran Periode {n}",
        "Rekapitulasi Belanja Modal Digitalisasi",
        "Laporan Keuangan Triwulan {n}",
    ],
    "KEG": [
        "Laporan Kegiatan Bimbingan Teknis Kearsipan {n}",
        "Laporan Lomba Arsip Digital Instansi",
        "Laporan Pameran Arsip Sejarah",
    ],
    "DIK": [
        "Sertifikat Diklat Pengelolaan Arsip Elektronik",
        "Dokumen Kurikulum Diklat Kearsipan",
        "Laporan Hasil Diklat Digitalisasi",
    ],
    "PERJ": [
        "Perjanjian Kerja Sama Digitalisasi Arsip",
        "Kontrak Pengadaan Pemindai Arsip",
        "Perjanjian Sewa Gudang Arsip",
    ],
    "ASET": [
        "Daftar Inventaris Perangkat Digitalisasi",
        "Bukti Kepemilikan Kendaraan Operasional",
        "Berita Acara Serah Terima Aset",
    ],
    "FOTO": [
        "Foto Kegiatan Pengarahan Kearsipan",
        "Dokumentasi Penataan Ruang Arsip",
        "Foto Kunjungan Delegasi Kearsipan {n}",
    ],
    "PETA": [
        "Peta Lokasi Gedung Arsip Daerah",
        "Peta Tata Ruang Ruang Penyimpanan",
        "Denah Zonasi Rak Arsip",
    ],
}

UNITS = ["Sekretariat", "Bidang Kearsipan", "Bidang Pemberdayaan", "Bidang Perencanaan", "UPT Arsip"]
STATUSES = ["draft", "active", "active", "active", "active", "inactive"]
CLASSIFICATIONS = ["public", "internal", "internal", "confidential", "secret"]
TYPES = ["document", "document", "text", "image", "video", "map", "audio"]


class Command(BaseCommand):
    help = "Isi database dengan data demo Arsip Digital Instansi."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Hapus data demo lalu buat ulang.")

    @transaction.atomic
    def handle(self, *args, **options):
        random.seed(2026)
        if options["reset"]:
            self.stdout.write("Menghapus data demo...")
            Notification.objects.all().delete()
            AuditLog.objects.all().delete()
            Loan.objects.all().delete()
            ArchiveFile.objects.all().delete()
            Archive.objects.all().delete()
            RetentionSchedule.objects.all().delete()
            Category.objects.all().delete()
            User.objects.exclude(is_superuser=True).delete()

        users = self._create_users()
        categories = self._create_categories()
        self._create_retention(categories)
        archives = self._create_archives(categories, users)
        self._create_loans(archives, users)
        self._create_audit_logs(users, archives)
        self._create_notifications(users)

        self.stdout.write(self.style.SUCCESS("Seed selesai."))
        self.stdout.write(f"  Pengguna   : {User.objects.count()}")
        self.stdout.write(f"  Kategori   : {Category.objects.count()}")
        self.stdout.write(f"  Arsip      : {Archive.objects.count()}")
        self.stdout.write(f"  Berkas     : {ArchiveFile.objects.count()}")
        self.stdout.write(f"  Peminjaman : {Loan.objects.count()}")
        self.stdout.write("  Akun demo  : admin/Admin12345!, arsiparis/Arsip12345!, staf/Staf12345!")

    def _create_users(self):
        data = [
            ("admin", "Administrator Sistem", "admin", "Sekretariat", "admin@instansi.go.id", "Admin12345!"),
            ("arsiparis", "Rina Arsiparis", "archivist", "Bidang Kearsipan", "rina@instansi.go.id", "Arsip12345!"),
            ("staf", "Budi Staf Umum", "staff", "Sekretariat", "budi@instansi.go.id", "Staf12345!"),
            ("dina", "Dina Pemberdayaan", "staff", "Bidang Pemberdayaan", "dina@instansi.go.id", "Staf12345!"),
        ]
        result = {}
        for username, full_name, role, unit, email, password in data:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "full_name": full_name,
                    "role": role,
                    "unit": unit,
                    "email": email,
                    "is_staff": role == "admin",
                    "is_superuser": role == "admin",
                },
            )
            if created:
                user.set_password(password)
                user.save()
            result[username] = user
        return result

    def _create_categories(self):
        by_code = {}
        for code, name, parent_code in CATEGORIES:
            parent = by_code.get(parent_code)
            category, _ = Category.objects.get_or_create(
                code=code,
                defaults={
                    "name": name,
                    "parent": parent,
                    "description": f"Kategori {name} pada tata kelola arsip instansi.",
                },
            )
            if parent and category.parent_id != parent.pk:
                category.parent = parent
                category.save(update_fields=["parent"])
            by_code[code] = category
        return by_code

    def _create_retention(self, categories):
        for code, (active, inactive, note) in RETENTION.items():
            category = categories.get(code)
            if not category:
                continue
            RetentionSchedule.objects.update_or_create(
                category=category,
                defaults={"active_years": active, "inactive_years": inactive, "description": note},
            )

    def _create_archives(self, categories, users):
        if Archive.objects.exists():
            return list(Archive.objects.all())

        creators = [users["arsiparis"], users["admin"], users["staf"]]
        archives = []
        today = timezone.localdate()
        counter = 0
        for code, titles in TITLES.items():
            category = categories[code]
            for index, template in enumerate(titles):
                for repeat in range(2):
                    counter += 1
                    months_back = (counter * 3) % 8
                    tanggal = today - dt.timedelta(days=months_back * 30 + (index * 3) % 20)
                    title = template.format(n=counter)
                    archive = Archive.objects.create(
                        title=title,
                        description=(
                            f"{title}. Dokumen ini merupakan bagian dari kategori "
                            f"{category.name} dan disimpan sesuai jadwal retensi instansi."
                        ),
                        category=category,
                        archive_type=random.choice(TYPES),
                        classification=random.choice(CLASSIFICATIONS),
                        status=random.choice(STATUSES),
                        unit=random.choice(UNITS),
                        lokasi_fisik=f"Rak {chr(65 + counter % 6)}-{counter % 12 + 1:02d}, Box {counter:03d}",
                        tanggal_arsip=tanggal,
                        retention_years=random.choice([2, 3, 5, 10]),
                        tags=f"{code.lower()},arsip,{tanggal.year}",
                        created_by=random.choice(creators),
                    )
                    archives.append(archive)

                    if counter % 3 == 0:
                        content = (
                            f"ARSIP DIGITAL INSTANSI\nKode: {archive.kode_arsip}\n"
                            f"Judul: {archive.title}\nUnit: {archive.unit}\n"
                        ).encode("utf-8")
                        checksum = hashlib.sha256(content).hexdigest()
                        ArchiveFile.objects.create(
                            archive=archive,
                            file=ContentFile(content, name=f"{archive.kode_arsip.lower()}.txt"),
                            original_name=f"{archive.kode_arsip.lower()}.txt",
                            size=len(content),
                            content_type="text/plain",
                            checksum=checksum,
                            uploaded_by=archive.created_by,
                        )
                        archive.is_digital = True
                        archive.save(update_fields=["is_digital", "updated_at"])

        # Pastikan ada arsip yang jatuh tempo retensi untuk demo pemusnahan.
        expired = archives[0]
        expired.tanggal_arsip = today - dt.timedelta(days=365 * 8)
        expired.retention_years = 5
        expired.status = Archive.Status.INACTIVE
        expired.save()
        return archives

    def _create_loans(self, archives, users):
        if Loan.objects.exists():
            return
        today = timezone.localdate()
        specs = [
            (users["staf"], 4, "pending"),
            (users["dina"], 6, "pending"),
            (users["staf"], 10, "approved"),
            (users["dina"], 2, "approved"),
            (users["staf"], 3, "returned"),
            (users["dina"], 5, "rejected"),
            (users["staf"], 20, "approved"),
        ]
        for borrower, days_ago, state in specs:
            archive = archives[days_ago % len(archives)]
            start = today - dt.timedelta(days=days_ago)
            due = start + dt.timedelta(days=7)
            loan = Loan.objects.create(
                archive=archive,
                borrower=borrower,
                purpose="Keperluan audit internal dan verifikasi data instansi.",
                start_date=start,
                due_date=due,
                status=state,
            )
            if state in {"approved", "returned"}:
                loan.approved_by = users["arsiparis"]
                loan.approved_at = timezone.now() - dt.timedelta(days=days_ago - 1)
            if state == "rejected":
                loan.rejection_reason = "Arsip sedang digunakan untuk pemeriksaan eksternal."
            if state == "returned":
                loan.returned_at = timezone.now() - dt.timedelta(days=1)
            loan.save()

    def _create_audit_logs(self, users, archives):
        if AuditLog.objects.exists():
            return
        actions = [
            AuditLog.Action.LOGIN,
            AuditLog.Action.CREATE,
            AuditLog.Action.UPDATE,
            AuditLog.Action.UPLOAD,
            AuditLog.Action.DOWNLOAD,
            AuditLog.Action.APPROVE,
            AuditLog.Action.EXPORT,
        ]
        for index in range(40):
            archive = archives[index % len(archives)]
            AuditLog.objects.create(
                user=random.choice(list(users.values())),
                action=random.choice(actions),
                object_type="Archive",
                object_id=str(archive.pk),
                description=f"Aktivitas demo pada arsip {archive.kode_arsip}.",
                ip_address=f"10.10.1.{20 + index % 30}",
            )

    def _create_notifications(self, users):
        if Notification.objects.exists():
            return
        Notification.objects.create(
            user=users["arsiparis"],
            title="Arsip siap dimusnahkan",
            message="Ada arsip yang telah melewati jatuh tempo retensi. Tinjau daftar pemusnahan.",
            link="/retention/",
        )
        Notification.objects.create(
            user=users["staf"],
            title="Peminjaman disetujui",
            message="Pengajuan peminjaman arsip Anda telah disetujui.",
            link="/loans/",
        )