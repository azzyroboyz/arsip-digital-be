import tempfile

from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase

from core.models import Category

User = get_user_model()
MEDIA_TEMP = tempfile.mkdtemp(prefix="arsip-test-media-")


@override_settings(MEDIA_ROOT=MEDIA_TEMP)
class BaseAPITestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            username="admin", password="Admin12345!", role=User.Role.ADMIN,
            full_name="Administrator", unit="Sekretariat",
        )
        cls.archivist = User.objects.create_user(
            username="arsiparis", password="Arsip12345!", role=User.Role.ARCHIVIST,
            full_name="Rina Arsiparis", unit="Bidang Kearsipan",
        )
        cls.staff = User.objects.create_user(
            username="staf", password="Staf12345!", role=User.Role.STAFF,
            full_name="Budi Staf", unit="Sekretariat",
        )
        cls.category = Category.objects.create(name="Surat Keputusan", code="SK")
        cls.category_child = Category.objects.create(
            name="Surat Tugas", code="ST", parent=cls.category
        )

    def login(self, username="admin", password="Admin12345!"):
        response = self.client.post(
            "/api/auth/login/", {"username": username, "password": password}, format="json"
        )
        return response