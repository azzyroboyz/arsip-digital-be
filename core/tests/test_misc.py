import datetime as dt

from django.utils import timezone
from rest_framework import status

from core.models import Archive, AuditLog, Category, Notification, RetentionSchedule
from core.tests.base import BaseAPITestCase


class CategoryTests(BaseAPITestCase):
    def test_list_includes_counts_and_hierarchy(self):
        self.client.force_authenticate(self.staff)
        Archive.objects.create(
            title="Arsip SK", category=self.category, created_by=self.archivist,
            tanggal_arsip=timezone.localdate(), retention_years=5,
        )
        response = self.client.get("/api/categories/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        parent = next(item for item in response.data["results"] if item["code"] == "SK")
        self.assertEqual(parent["archive_count"], 1)
        self.assertEqual(parent["children_count"], 1)

    def test_staff_cannot_create_category(self):
        self.client.force_authenticate(self.staff)
        response = self.client.post(
            "/api/categories/", {"name": "Baru", "code": "BR"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_archivist_can_create_and_code_is_uppercased(self):
        self.client.force_authenticate(self.archivist)
        response = self.client.post(
            "/api/categories/", {"name": "Keuangan", "code": "keu"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["code"], "KEU")

    def test_duplicate_code_rejected(self):
        self.client.force_authenticate(self.archivist)
        response = self.client.post(
            "/api/categories/", {"name": "Duplikat", "code": "SK"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_category_cannot_be_own_parent(self):
        self.client.force_authenticate(self.archivist)
        response = self.client.patch(
            f"/api/categories/{self.category.pk}/", {"parent": self.category.pk}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_delete_category_with_archives_is_protected(self):
        Archive.objects.create(
            title="Arsip terlindungi", category=self.category, created_by=self.archivist,
            tanggal_arsip=timezone.localdate(), retention_years=5,
        )
        self.client.force_authenticate(self.archivist)
        response = self.client.delete(f"/api/categories/{self.category.pk}/")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(Category.objects.filter(pk=self.category.pk).exists())


class RetentionTests(BaseAPITestCase):
    def test_create_schedule(self):
        self.client.force_authenticate(self.archivist)
        response = self.client.post(
            "/api/retention-schedules/",
            {"category": self.category.pk, "active_years": 5, "inactive_years": 5, "description": "JRA 2025"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["total_years"], 10)
        self.assertTrue(RetentionSchedule.objects.filter(category=self.category).exists())

    def test_due_list_filters_expired_archives(self):
        expired = Archive.objects.create(
            title="Arsip Kedaluwarsa", category=self.category, created_by=self.archivist,
            tanggal_arsip=timezone.localdate() - dt.timedelta(days=365 * 10),
            retention_years=5, status=Archive.Status.INACTIVE,
        )
        Archive.objects.create(
            title="Arsip Masih Aktif", category=self.category, created_by=self.archivist,
            tanggal_arsip=timezone.localdate(), retention_years=10,
        )
        self.client.force_authenticate(self.staff)
        response = self.client.get("/api/retention/due/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["total"], 1)
        self.assertEqual(response.data["items"][0]["kode_arsip"], expired.kode_arsip)


class DashboardTests(BaseAPITestCase):
    def setUp(self):
        for index in range(4):
            Archive.objects.create(
                title=f"Arsip {index}", category=self.category, created_by=self.archivist,
                tanggal_arsip=timezone.localdate(), retention_years=5,
                classification=Archive.Classification.PUBLIC if index % 2 else Archive.Classification.INTERNAL,
            )

    def test_dashboard_returns_aggregates(self):
        self.client.force_authenticate(self.staff)
        response = self.client.get("/api/dashboard/stats/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["total_archives"], 4)
        self.assertEqual(response.data["total_categories"], 2)
        self.assertEqual(sum(response.data["by_status"].values()), 4)
        self.assertIn("monthly_trend", response.data)
        self.assertEqual(len(response.data["monthly_trend"]), 6)

    def test_export_csv(self):
        self.client.force_authenticate(self.staff)
        response = self.client.get("/api/reports/archives.csv")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("text/csv", response["Content-Type"])
        body = response.content.decode("utf-8")
        self.assertIn("kode_arsip,judul,kategori", body)
        self.assertIn("Arsip 0", body)
        self.assertTrue(AuditLog.objects.filter(action=AuditLog.Action.EXPORT).exists())


class AuditTests(BaseAPITestCase):
    def setUp(self):
        AuditLog.objects.create(
            user=self.archivist, action=AuditLog.Action.CREATE,
            object_type="Archive", object_id="1", description="Tambah arsip",
        )

    def test_only_admin_can_read_audit(self):
        self.client.force_authenticate(self.archivist)
        self.assertEqual(self.client.get("/api/audit-logs/").status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.admin)
        response = self.client.get("/api/audit-logs/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)

    def test_filter_by_action(self):
        self.client.force_authenticate(self.admin)
        response = self.client.get("/api/audit-logs/?action=create")
        self.assertEqual(response.data["count"], 1)
        empty = self.client.get("/api/audit-logs/?action=delete")
        self.assertEqual(empty.data["count"], 0)


class NotificationTests(BaseAPITestCase):
    def setUp(self):
        Notification.objects.create(user=self.staff, title="Halo", message="Pesan uji")

    def test_list_only_own_notifications(self):
        self.client.force_authenticate(self.staff)
        response = self.client.get("/api/notifications/")
        self.assertEqual(response.data["count"], 1)

        self.client.force_authenticate(self.archivist)
        response = self.client.get("/api/notifications/")
        self.assertEqual(response.data["count"], 0)

    def test_mark_read_and_read_all(self):
        self.client.force_authenticate(self.staff)
        notif = Notification.objects.get(user=self.staff)
        response = self.client.post(f"/api/notifications/{notif.pk}/read/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        notif.refresh_from_db()
        self.assertTrue(notif.is_read)

        Notification.objects.create(user=self.staff, title="Kedua", message="Pesan")
        all_read = self.client.post("/api/notifications/read-all/")
        self.assertEqual(all_read.status_code, status.HTTP_200_OK)
        self.assertEqual(all_read.data["updated"], 1)


class HealthTests(BaseAPITestCase):
    def test_health_is_public(self):
        response = self.client.get("/health/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "ok")
        self.assertEqual(response.data["database"], "ok")

    def test_api_requires_auth(self):
        response = self.client.get("/api/archives/")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_swagger_schema_is_public(self):
        response = self.client.get("/api/schema/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("openapi", response.content.decode("utf-8").lower())