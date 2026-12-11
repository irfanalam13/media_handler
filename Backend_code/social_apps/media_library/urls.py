from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import MediaViewSet, serve_public_media

router = DefaultRouter()
router.register("media", MediaViewSet, basename="media")

urlpatterns = [
    path("public/media/<int:media_id>/", serve_public_media, name="public-media"),
    path("", include(router.urls)),
]
