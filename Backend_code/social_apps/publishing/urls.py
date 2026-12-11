from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import AIDraftView, ContentViewSet, DraftViewSet, PublishingCapabilitiesView

router = DefaultRouter()
router.register("contents", ContentViewSet, basename="content")
router.register("drafts", DraftViewSet, basename="draft")

urlpatterns = [
    path("ai/draft/", AIDraftView.as_view()),
    path("publishing/capabilities/", PublishingCapabilitiesView.as_view()),
    path("", include(router.urls)),
]
