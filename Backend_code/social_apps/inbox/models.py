
from django.conf import settings
from django.db import models


class SocialInteraction(models.Model):
    TYPE_CHOICES = [
        ("comment", "Comment"),
        ("mention", "Mention"),
    ]
    ANALYSIS_STATUS_CHOICES = [
        ("pending", "Pending"),
        ("processing", "Processing"),
        ("completed", "Completed"),
        ("failed", "Failed"),
    ]
    account = models.ForeignKey(
        "core.ConnectedAccount",
        on_delete=models.CASCADE,
        related_name="interactions",
    )
    interaction_type = models.CharField(max_length=16, choices=TYPE_CHOICES)
    external_id = models.CharField(max_length=255)
    post_id = models.CharField(max_length=255, blank=True)
    author = models.CharField(max_length=255, blank=True)
    text = models.TextField(blank=True)
    occurred_at = models.DateTimeField(null=True, blank=True)
    is_read = models.BooleanField(default=False)
    metrics = models.JSONField(default=dict, blank=True)
    analysis_status = models.CharField(
        max_length=16,
        choices=ANALYSIS_STATUS_CHOICES,
        default="pending",
        db_index=True,
    )
    analysis_result = models.JSONField(default=dict, blank=True)
    analysis_model = models.CharField(max_length=100, blank=True)
    analysis_error_code = models.CharField(max_length=80, blank=True)
    analysis_started_at = models.DateTimeField(null=True, blank=True)
    analyzed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "core"
        constraints = [
            models.UniqueConstraint(
                fields=["account", "interaction_type", "external_id"],
                name="unique_account_social_interaction",
            )
        ]
        indexes = [
            models.Index(
                fields=["account", "is_read", "-created_at"],
                name="inbox_account_unread",
            ),
            models.Index(
                fields=["interaction_type", "-created_at"],
                name="inbox_type_created",
            ),
            models.Index(
                fields=["analysis_status", "created_at"],
                name="inbox_analysis_status",
            ),
        ]


class SocialPost(models.Model):
    account = models.ForeignKey(
        "core.ConnectedAccount",
        on_delete=models.CASCADE,
        related_name="discovered_posts",
    )
    external_id = models.CharField(max_length=255)
    title = models.CharField(max_length=500, blank=True)
    text = models.TextField(blank=True)
    media_type = models.CharField(max_length=50, blank=True)
    permalink = models.URLField(max_length=2048, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    comments_cursor = models.CharField(max_length=2048, blank=True)
    comments_backfill_complete = models.BooleanField(default=False)
    comments_error_code = models.CharField(max_length=80, blank=True)
    last_comments_synced_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "core"
        constraints = [
            models.UniqueConstraint(
                fields=["account", "external_id"],
                name="unique_account_discovered_post",
            )
        ]
        indexes = [
            models.Index(
                fields=["account", "-published_at"],
                name="discovered_post_recent",
            ),
            models.Index(
                fields=["account", "comments_backfill_complete", "created_at"],
                name="discovered_post_backfill",
            ),
        ]


class AccountSyncState(models.Model):
    account = models.OneToOneField(
        "core.ConnectedAccount",
        on_delete=models.CASCADE,
        related_name="interaction_sync_state",
    )
    posts_cursor = models.CharField(max_length=2048, blank=True)
    posts_backfill_complete = models.BooleanField(default=False)
    mentions_cursor = models.CharField(max_length=2048, blank=True)
    last_synced_at = models.DateTimeField(null=True, blank=True)
    error_code = models.CharField(max_length=80, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "core"


class ReplyPreferences(models.Model):
    owner = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="social_reply_preferences",
    )
    communication_style = models.TextField(
        default="Friendly, clear, helpful, and concise.",
        max_length=2000,
    )
    business_knowledge = models.TextField(blank=True, max_length=10000)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "core"


class ReplyDraft(models.Model):
    STATUS_CHOICES = [
        ("draft", "Draft"),
        ("approved", "Approved"),
        ("publishing", "Publishing"),
        ("published", "Published"),
        ("rejected", "Rejected"),
    ]
    SAFETY_STATUS_CHOICES = [
        ("unreviewed", "Unreviewed"),
        ("safe", "Safe"),
        ("sensitive", "Sensitive"),
        ("inappropriate", "Inappropriate"),
    ]
    interaction = models.OneToOneField(
        "core.SocialInteraction",
        on_delete=models.CASCADE,
        related_name="reply_draft",
    )
    text = models.TextField(max_length=4000)
    language = models.CharField(max_length=80)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="draft")
    safety_status = models.CharField(
        max_length=16,
        choices=SAFETY_STATUS_CHOICES,
        default="unreviewed",
    )
    safety_reason = models.CharField(max_length=400, blank=True)
    external_reply_id = models.CharField(max_length=255, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "core"


class ReplyPublicationAttempt(models.Model):
    STATUS_CHOICES = [
        ("publishing", "Publishing"),
        ("succeeded", "Succeeded"),
        ("failed", "Failed"),
        ("unknown", "Outcome unknown"),
    ]
    reply_draft = models.ForeignKey(
        "core.ReplyDraft",
        on_delete=models.CASCADE,
        related_name="publication_attempts",
    )
    attempt_number = models.PositiveIntegerField()
    status = models.CharField(max_length=16, choices=STATUS_CHOICES)
    error_code = models.CharField(max_length=80, blank=True)
    message = models.TextField(blank=True)
    external_reply_id = models.CharField(max_length=255, blank=True)
    safe_to_retry = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        app_label = "core"
        constraints = [
            models.UniqueConstraint(
                fields=["reply_draft", "attempt_number"],
                name="unique_reply_publication_attempt",
            )
        ]
        ordering = ["-attempt_number"]
