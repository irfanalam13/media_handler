"""Compatibility exports for serializers owned by their feature apps."""

from social_apps.accounts.serializers import AccountSerializer, LoginSerializer
from social_apps.agent.serializers import AgentControlSerializer
from social_apps.analytics.serializers import AnalyticsReportRequestSerializer, MetricSerializer
from social_apps.inbox.serializers import (
    ReplyApprovalSerializer,
    ReplyDraftSerializer,
    ReplyGenerationRequestSerializer,
    ReplyPreferencesSerializer,
    ReplyPublicationAttemptSerializer,
    ReplyPublishConfirmationSerializer,
    ReplyTextSerializer,
    SocialInteractionSerializer,
)
from social_apps.media_library.serializers import MediaSerializer
from social_apps.publishing.serializers import (
    ContentCreateSerializer,
    ContentPublishRequestSerializer,
    ContentSerializer,
    DraftSerializer,
    PlatformVariantInputSerializer,
    PublishingAttemptSerializer,
    PublishRequestSerializer,
)

__all__ = [
    "AccountSerializer",
    "AgentControlSerializer",
    "AnalyticsReportRequestSerializer",
    "ContentCreateSerializer",
    "ContentPublishRequestSerializer",
    "ContentSerializer",
    "DraftSerializer",
    "LoginSerializer",
    "MediaSerializer",
    "MetricSerializer",
    "PlatformVariantInputSerializer",
    "PublishRequestSerializer",
    "PublishingAttemptSerializer",
    "ReplyApprovalSerializer",
    "ReplyDraftSerializer",
    "ReplyGenerationRequestSerializer",
    "ReplyPreferencesSerializer",
    "ReplyPublishConfirmationSerializer",
    "ReplyPublicationAttemptSerializer",
    "ReplyTextSerializer",
    "SocialInteractionSerializer",
]
