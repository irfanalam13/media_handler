from django.urls import path
from rest_framework.routers import DefaultRouter

from .agent_views import (
    AgentActionView,
    AgentControlView,
    AgentConversationDetailView,
    AgentConversationListView,
    AgentRunView,
)
from .integrations.views import OAuthCallbackView, OAuthConnectView, ProviderStatusView
from .integrations.webhooks import MetaWebhookView
from .views import (
    AccountViewSet,
    AIDraftView,
    AnalyticsRecommendationsView,
    AnalyticsReportView,
    ContentViewSet,
    CsrfView,
    DraftViewSet,
    HealthView,
    InboxViewSet,
    LoginView,
    LogoutView,
    MediaViewSet,
    MetricViewSet,
    MeView,
    serve_public_media,
)

router=DefaultRouter()
router.register("accounts",AccountViewSet,basename="account")
router.register("contents",ContentViewSet,basename="content")
router.register("media",MediaViewSet,basename="media")
router.register("drafts",DraftViewSet,basename="draft")
router.register("metrics",MetricViewSet,basename="metric")
router.register("inbox",InboxViewSet,basename="inbox")

urlpatterns=[
    path("agent/control/", AgentControlView.as_view()),
    path("agent/conversations/", AgentConversationListView.as_view()),
    path("agent/conversations/<int:pk>/", AgentConversationDetailView.as_view()),
    path("agent/run/", AgentRunView.as_view()),
    path("agent/actions/<int:pk>/confirm/", AgentActionView.as_view(), {"operation": "confirm"}),
    path("agent/actions/<int:pk>/cancel/", AgentActionView.as_view(), {"operation": "cancel"}),
    path("health/",HealthView.as_view()),
    path("public/media/<int:media_id>/", serve_public_media, name="public-media"),
    path("auth/csrf/",CsrfView.as_view()),
    path("auth/login/",LoginView.as_view()),
    path("auth/logout/",LogoutView.as_view()),
    path("auth/me/",MeView.as_view()),
    path("integrations/providers/", ProviderStatusView.as_view()),
    path("integrations/<str:platform>/connect/", OAuthConnectView.as_view()),
    path("integrations/<str:platform>/callback/", OAuthCallbackView.as_view()),
    path("webhooks/meta/", MetaWebhookView.as_view()),
    path("ai/draft/",AIDraftView.as_view()),
    path("analytics/report/", AnalyticsReportView.as_view()),
    path("analytics/recommendations/", AnalyticsRecommendationsView.as_view()),
]+router.urls
