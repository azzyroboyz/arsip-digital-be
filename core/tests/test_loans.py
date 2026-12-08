import datetime as dt

from django.utils import timezone
from rest_framework import status

from core.models import Archive, Loan
from core.tests.base import BaseAPITestCase


class LoanWorkflowTests(BaseAPITestCase):
    def setUp(self):
        self.archive = Archive.objects.create(
            title="Arsip untuk Dipinjam",
            category=self.category,
            created_by=self.archivist,
            tanggal_arsip=timezone.localdate(),
            retention_years=5,
        )

    def create_loan(self, **overrides):
        data = {
            "archive": self.archive.pk,
            "purpose": "Keperluan audit internal.",
            "start_date": timezone.localdate().isoformat(),
            "due_date": (timezone.localdate() + dt.timedelta(days=7)).isoformat(),
        }
        data.update(overrides)
        return self.client.post("/api/loans/", data, format="json")

    def test_staff_creates_loan_as_own_borrower(self):
        self.client.force_authenticate(self.staff)
        response = self.create_loan()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["borrower"], self.staff.pk)
        self.assertEqual(response.data["status"], "pending")

    def test_due_date_before_start_rejected(self):
        self.client.force_authenticate(self.staff)
        response = self.create_loan(
            start_date="2026-12-10", due_date="2026-12-01"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_archivist_approves_loan(self):
        self.client.force_authenticate(self.staff)
        loan_id = self.create_loan().data["id"]
        self.client.force_authenticate(self.archivist)
        response = self.client.post(f"/api/loans/{loan_id}/approve/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "approved")
        self.assertEqual(response.data["approved_by"], self.archivist.pk)

    def test_staff_cannot_approve(self):
        self.client.force_authenticate(self.staff)
        loan_id = self.create_loan().data["id"]
        response = self.client.post(f"/api/loans/{loan_id}/approve/")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_reject_with_reason(self):
        self.client.force_authenticate(self.staff)
        loan_id = self.create_loan().data["id"]
        self.client.force_authenticate(self.archivist)
        response = self.client.post(
            f"/api/loans/{loan_id}/reject/", {"reason": "Arsip dipakai audit."}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "rejected")
        self.assertEqual(response.data["rejection_reason"], "Arsip dipakai audit.")

    def test_cannot_approve_twice(self):
        self.client.force_authenticate(self.staff)
        loan_id = self.create_loan().data["id"]
        self.client.force_authenticate(self.archivist)
        self.client.post(f"/api/loans/{loan_id}/approve/")
        second = self.client.post(f"/api/loans/{loan_id}/approve/")
        self.assertEqual(second.status_code, status.HTTP_400_BAD_REQUEST)

    def test_return_archive(self):
        self.client.force_authenticate(self.staff)
        loan_id = self.create_loan().data["id"]
        self.client.force_authenticate(self.archivist)
        self.client.post(f"/api/loans/{loan_id}/approve/")
        self.client.force_authenticate(self.staff)
        response = self.client.post(f"/api/loans/{loan_id}/return/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "returned")
        self.assertIsNotNone(Loan.objects.get(pk=loan_id).returned_at)

    def test_overdue_is_refreshed_on_list(self):
        loan = Loan.objects.create(
            archive=self.archive,
            borrower=self.staff,
            purpose="Uji terlambat",
            start_date=timezone.localdate() - dt.timedelta(days=20),
            due_date=timezone.localdate() - dt.timedelta(days=5),
            status=Loan.Status.APPROVED,
        )
        self.client.force_authenticate(self.archivist)
        response = self.client.get("/api/loans/?status=overdue")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        loan.refresh_from_db()
        self.assertEqual(loan.status, Loan.Status.OVERDUE)
        self.assertTrue(loan.is_overdue)

    def test_staff_sees_only_own_loans(self):
        self.client.force_authenticate(self.staff)
        self.create_loan()
        self.client.force_authenticate(self.archivist)
        self.create_loan()
        self.client.force_authenticate(self.staff)
        response = self.client.get("/api/loans/")
        self.assertEqual(response.data["count"], 1)

    def test_approval_creates_notification_for_borrower(self):
        self.client.force_authenticate(self.staff)
        loan_id = self.create_loan().data["id"]
        self.client.force_authenticate(self.archivist)
        self.client.post(f"/api/loans/{loan_id}/approve/")
        self.client.force_authenticate(self.staff)
        response = self.client.get("/api/notifications/")
        self.assertGreaterEqual(response.data["count"], 1)