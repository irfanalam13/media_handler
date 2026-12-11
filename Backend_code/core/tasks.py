"""Compatibility exports for Celery tasks split by domain."""

from social_apps.analytics.tasks import sync_supported_metrics, sync_view_analytics
from social_apps.inbox.tasks import (
    analyze_pending_interactions,
    process_meta_webhook,
    recover_stalled_reply_publications,
    sync_social_interactions,
)
from social_apps.publishing.tasks import publish_due_posts, publish_one

__all__ = [
    "analyze_pending_interactions",
    "process_meta_webhook",
    "publish_due_posts",
    "publish_one",
    "recover_stalled_reply_publications",
    "sync_social_interactions",
    "sync_supported_metrics",
    "sync_view_analytics",
]
