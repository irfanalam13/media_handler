from django.urls import path

from .views import (
    AgentActionView,
    AgentControlView,
    AgentConversationDetailView,
    AgentConversationListView,
    AgentRunView,
)

urlpatterns = [
    path("agent/control/", AgentControlView.as_view()),
    path("agent/conversations/", AgentConversationListView.as_view()),
    path("agent/conversations/<int:pk>/", AgentConversationDetailView.as_view()),
    path("agent/run/", AgentRunView.as_view()),
    path("agent/actions/<int:pk>/confirm/", AgentActionView.as_view(), {"operation": "confirm"}),
    path("agent/actions/<int:pk>/cancel/", AgentActionView.as_view(), {"operation": "cancel"}),
]
