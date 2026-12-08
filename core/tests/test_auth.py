from django.contrib.auth import get_user_model
from rest_framework import status

from core.tests.base import BaseAPITestCase

User = get_user_model()


class AuthTests(BaseAPITestCase):
    def test_register_creates_staff_user(self):
        response = self.client.post(
            "/api/auth/register/",
            {
                "username": "pengguna_baru",
                "email": "baru@instansi.go.id",
                "full_name": "Pengguna Baru",
                "unit": "Umum",
                "password": "Rahasia123!",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        user = User.objects.get(username="pengguna_baru")
        self.assertEqual(user.role, User.Role.STAFF)
        self.assertTrue(user.check_password("Rahasia123!"))

    def test_register_rejects_duplicate_username(self):
        response = self.client.post(
            "/api/auth/register/",
            {"username": "admin", "password": "Rahasia123!"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_register_rejects_short_password(self):
        response = self.client.post(
            "/api/auth/register/",
            {"username": "pendek", "password": "123"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_login_returns_jwt_and_user(self):
        response = self.login()
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)
        self.assertEqual(response.data["user"]["username"], "admin")
        self.assertEqual(response.data["user"]["role"], "admin")

    def test_login_rejects_wrong_password(self):
        response = self.client.post(
            "/api/auth/login/", {"username": "admin", "password": "salah"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("detail", response.data)

    def test_me_requires_authentication(self):
        response = self.client.get("/api/auth/me/")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_me_with_bearer_token(self):
        token = self.login().data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        response = self.client.get("/api/auth/me/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["username"], "admin")

    def test_me_rejects_invalid_token(self):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer token-palsu")
        response = self.client.get("/api/auth/me/")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_refresh_token_returns_new_access(self):
        tokens = self.login().data
        response = self.client.post("/api/auth/refresh/", {"refresh": tokens["refresh"]}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)

    def test_refresh_rejects_access_token(self):
        tokens = self.login().data
        response = self.client.post("/api/auth/refresh/", {"refresh": tokens["access"]}, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class UserManagementTests(BaseAPITestCase):
    def test_only_admin_can_list_users(self):
        self.client.force_authenticate(self.staff)
        response = self.client.get("/api/users/")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.admin)
        response = self.client.get("/api/users/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(response.data["count"], 3)

    def test_admin_can_create_user_with_password(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            "/api/users/",
            {
                "username": "operator",
                "email": "operator@instansi.go.id",
                "full_name": "Operator Arsip",
                "role": "staff",
                "unit": "Umum",
                "password": "Rahasia123!",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(User.objects.get(username="operator").check_password("Rahasia123!"))