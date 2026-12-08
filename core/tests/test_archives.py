import hashlib

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework import status

from core.models import Archive, ArchiveFile, AuditLog
from core.tests.base import BaseAPITestCase

User = get_user_model()


class ArchiveCrudTests(BaseAPITestCase):
    def payload(self, **overrides):
        data = {
            "title": "Surat Keputusan Nomor 45 Tahun 2026",
            "description": "Penetapan tim pengelola arsip.",
            "category": self.category.pk,
            "archive_type": "document",
            "classification": "internal",
            "status": "active",
            "unit": "Sekretariat",
            "lokasi_fisik": "Rak A-01",
            "tanggal_arsip": "2026-11-20",
            "retention_years": 5,
            "tags": "sk,arsip",
        }
        data.update(overrides)
        return data

    def test_staff_cannot_create_archive(self):
        self.client.force_authenticate(self.staff)
        response = self.client.post("/api/archives/", self.payload(), format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_archivist_can_create_archive_and_code_is_generated(self):
        self.client.force_authenticate(self.archivist)
        response = self.client.post("/api/archives/", self.payload(), format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(response.data["kode_arsip"].startswith("ARS-2026-"))
        self.assertEqual(response.data["retention_expiry"], "2031-11-20")
        self.assertEqual(response.data["created_by"], self.archivist.pk)

    def test_retention_expiry_handles_leap_day(self):
        self.client.force_authenticate(self.archivist)
        response = self.client.post(
            "/api/archives/",
            self.payload(tanggal_arsip="2024-02-29", retention_years=1),
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["retention_expiry"], "2025-02-28")

    def test_list_supports_search_filter_and_pagination(self):
        self.client.force_authenticate(self.archivist)
        for i in range(3):
            payload = self.payload(title=f"Laporan Kegiatan {i}", category=self.category.pk)
            self.client.post("/api/archives/", payload, format="json")
        response = self.client.get("/api/archives/?search=Laporan&page_size=2")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 3)
        self.assertEqual(len(response.data["results"]), 2)
        self.assertEqual(response.data["total_pages"], 2)

        filtered = self.client.get("/api/archives/?classification=internal")
        self.assertEqual(filtered.data["count"], 3)

    def test_detail_increments_view_counter(self):
        self.client.force_authenticate(self.archivist)
        created = self.client.post("/api/archives/", self.payload(), format="json").data
        self.client.get(f"/api/archives/{created['id']}/")
        archive = Archive.objects.get(pk=created["id"])
        self.assertEqual(archive.views_count, 1)

    def test_update_and_delete(self):
        self.client.force_authenticate(self.archivist)
        created = self.client.post("/api/archives/", self.payload(), format="json").data
        patched = self.client.patch(
            f"/api/archives/{created['id']}/", {"status": "inactive"}, format="json"
        )
        self.assertEqual(patched.status_code, status.HTTP_200_OK)
        self.assertEqual(patched.data["status"], "inactive")

        deleted = self.client.delete(f"/api/archives/{created['id']}/")
        self.assertEqual(deleted.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Archive.objects.filter(pk=created["id"]).exists())

    def test_create_writes_audit_log(self):
        self.client.force_authenticate(self.archivist)
        created = self.client.post("/api/archives/", self.payload(), format="json").data
        self.assertTrue(
            AuditLog.objects.filter(
                action=AuditLog.Action.CREATE, object_id=str(created["id"])
            ).exists()
        )

    def test_invalid_retention_years_rejected(self):
        self.client.force_authenticate(self.archivist)
        response = self.client.post("/api/archives/", self.payload(retention_years=0), format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class ArchiveFileTests(BaseAPITestCase):
    def setUp(self):
        self.client.force_authenticate(self.archivist)
        self.archive = Archive.objects.create(
            title="Dokumen Uji Berkas",
            category=self.category,
            created_by=self.archivist,
            tanggal_arsip=timezone.localdate(),
            retention_years=5,
        )

    def test_upload_computes_sha256_and_marks_digital(self):
        content = b"kandungan berkas uji"
        upload = SimpleUploadedFile("uji.txt", content, content_type="text/plain")
        response = self.client.post(
            f"/api/archives/{self.archive.pk}/upload/", {"file": upload}, format="multipart"
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        expected = hashlib.sha256(content).hexdigest()
        self.assertEqual(response.data["checksum"], expected)
        self.assertEqual(response.data["original_name"], "uji.txt")
        self.archive.refresh_from_db()
        self.assertTrue(self.archive.is_digital)

    def test_upload_requires_file(self):
        response = self.client.post(f"/api/archives/{self.archive.pk}/upload/", {}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_verify_checksum(self):
        content = b"verifikasi checksum"
        upload = SimpleUploadedFile("verifikasi.txt", content, content_type="text/plain")
        file_data = self.client.post(
            f"/api/archives/{self.archive.pk}/upload/", {"file": upload}, format="multipart"
        ).data
        response = self.client.get(
            f"/api/archives/{self.archive.pk}/verify/?file_id={file_data['id']}"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["valid"])

    def test_download_returns_file(self):
        upload = SimpleUploadedFile("unduh.txt", b"isi unduhan", content_type="text/plain")
        file_data = self.client.post(
            f"/api/archives/{self.archive.pk}/upload/", {"file": upload}, format="multipart"
        ).data
        response = self.client.get(
            f"/api/archives/{self.archive.pk}/download/?file_id={file_data['id']}"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(b"".join(response.streaming_content), b"isi unduhan")
        self.assertTrue(
            AuditLog.objects.filter(action=AuditLog.Action.DOWNLOAD).exists()
        )

    def test_download_missing_file_returns_404(self):
        response = self.client.get(f"/api/archives/{self.archive.pk}/download/?file_id=9999")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)