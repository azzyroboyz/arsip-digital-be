from django.urls import include, path
from rest_framework.routers import DefaultRouter

from core.views import (
    ArchiveViewSet,
    AuditLogViewSet,
    CategoryViewSet,
    DashboardView,
    LoanViewSet,
    LoginView,
    MeView,
    NotificationViewSet,
    RefreshView,
    RegisterView,
    ReportExportView,
    RetentionDueView,
    RetentionScheduleViewSet,
    UserViewSet,
)

router = DefaultRouter()
router.register("users", UserViewSet, basename="user")
router.register("categories", CategoryViewSet, basename="category")
router.register("archives", ArchiveViewSet, basename="archive")
router.register("loans", LoanViewSet, basename="loan")
router.register("retention-schedules", RetentionScheduleViewSet, basename="retention")
router.register("audit-logs", AuditLogViewSet, basename="audit-log")
router.register("notifications", NotificationViewSet, basename="notification")

urlpatterns = [
    path("auth/register/", RegisterView.as_view(), name="auth-register"),
    path("auth/login/", LoginView.as_view(), name="auth-login"),
    path("auth/refresh/", RefreshView.as_view(), name="auth-refresh"),
    path("auth/me/", MeView.as_view(), name="auth-me"),
    path("dashboard/stats/", DashboardView.as_view(), name="dashboard-stats"),
    path("retention/due/", RetentionDueView.as_view(), name="retention-due"),
    path("reports/archives.csv", ReportExportView.as_view(), name="report-archives"),
    path("", include(router.urls)),
]