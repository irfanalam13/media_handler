from django.urls import include, path
from rest_framework.routers import DefaultRouter

from core.integrations.views import OAuthCallbackView, OAuthConnectView, ProviderStatusView
from core.integrations.webhooks import MetaWebhookView

from .views import AccountViewSet, CsrfView, LoginView, LogoutView, MeView

router = DefaultRouter()
router.register("accounts", AccountViewSet, basename="account")

urlpatterns = [
    path("auth/csrf/", CsrfView.as_view()),
    path("auth/login/", LoginView.as_view()),
    path("auth/logout/", LogoutView.as_view()),
    path("auth/me/", MeView.as_view()),
    path("integrations/providers/", ProviderStatusView.as_view()),
    path("integrations/<str:platform>/connect/", OAuthConnectView.as_view()),
    path("integrations/<str:platform>/callback/", OAuthCallbackView.as_view()),
    path("webhooks/meta/", MetaWebhookView.as_view()),
    path("", include(router.urls)),
]
