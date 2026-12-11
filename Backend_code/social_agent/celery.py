import os
from celery import Celery
from celery.schedules import crontab

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "social_agent.settings")
app = Celery("social_agent")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
app.conf.beat_schedule = {
    "publish-due-posts": {"task": "core.tasks.publish_due_posts", "schedule": 60.0},
    "sync-supported-metrics": {"task": "core.tasks.sync_supported_metrics", "schedule": crontab(minute=15)},
    "sync-view-analytics": {
        "task": "core.tasks.sync_view_analytics",
        "schedule": crontab(hour=2, minute=15),
    },
    "sync-social-interactions": {
        "task": "core.tasks.sync_social_interactions",
        "schedule": crontab(minute="*/5"),
    },
    "analyze-pending-interactions": {
        "task": "core.tasks.analyze_pending_interactions",
        "schedule": crontab(minute="*/2"),
    },
    "recover-stalled-reply-publications": {
        "task": "core.tasks.recover_stalled_reply_publications",
        "schedule": crontab(minute="*/1"),
    },
}
