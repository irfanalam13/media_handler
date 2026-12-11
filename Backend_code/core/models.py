"""Compatibility exports for models owned by the product-domain apps.

The explicit ``app_label = "core"`` declarations preserve existing model labels,
migration history, and database table names while keeping definitions in domains.
"""

from social_apps.accounts.models import ConnectedAccount, OAuthState
from social_apps.agent.models import AgentAction, AgentControl, AgentConversation
from social_apps.analytics.models import MetricSnapshot
from social_apps.inbox.models import (
    AccountSyncState,
    ReplyDraft,
    ReplyPreferences,
    ReplyPublicationAttempt,
    SocialInteraction,
    SocialPost,
)
from social_apps.media_library.models import Media
from social_apps.publishing.models import Content, Draft, PublishingAttempt

__all__ = [
    "AgentAction",
    "AgentControl",
    "AgentConversation",
    "AccountSyncState",
    "ConnectedAccount",
    "Content",
    "Draft",
    "Media",
    "MetricSnapshot",
    "OAuthState",
    "PublishingAttempt",
    "ReplyDraft",
    "ReplyPreferences",
    "ReplyPublicationAttempt",
    "SocialInteraction",
    "SocialPost",
]
