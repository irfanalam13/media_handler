from django.urls import include, path

from .views import HealthView

urlpatterns = [
    path("health/", HealthView.as_view()),
    path("", include("social_apps.accounts.urls")),
    path("", include("social_apps.publishing.urls")),
    path("", include("social_apps.media_library.urls")),
    path("", include("social_apps.inbox.urls")),
    path("", include("social_apps.analytics.urls")),
    path("", include("social_apps.agent.urls")),
]
