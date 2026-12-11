"""Compatibility exports for API views, organized by domain."""

from core.health_views import HealthView
from social_apps.accounts.views import AccountViewSet, CsrfView, LoginView, LogoutView, MeView
from social_apps.analytics.views import (
    AnalyticsRecommendationsView,
    AnalyticsReportView,
    MetricViewSet,
)
from social_apps.inbox.views import InboxPagination, InboxViewSet
from social_apps.media_library.views import (
    CloudinaryServiceUnavailable,
    MediaViewSet,
    serve_public_media,
)
from social_apps.publishing.views import AIDraftView, ContentViewSet, DraftViewSet

__all__ = [
    "AIDraftView",
    "AccountViewSet",
    "AnalyticsRecommendationsView",
    "AnalyticsReportView",
    "CloudinaryServiceUnavailable",
    "ContentViewSet",
    "CsrfView",
    "DraftViewSet",
    "HealthView",
    "InboxPagination",
    "InboxViewSet",
    "LoginView",
    "LogoutView",
    "MeView",
    "MediaViewSet",
    "MetricViewSet",
    "serve_public_media",
]
