from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AnalyticsRecommendationsView,
    AnalyticsReportView,
    AnalyticsSyncView,
    MetricViewSet,
)

router = DefaultRouter()
router.register("metrics", MetricViewSet, basename="metric")

urlpatterns = [
    path("analytics/report/", AnalyticsReportView.as_view()),
    path("analytics/recommendations/", AnalyticsRecommendationsView.as_view()),
    path("analytics/sync/", AnalyticsSyncView.as_view()),
    path("", include(router.urls)),
]
