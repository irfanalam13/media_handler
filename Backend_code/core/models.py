from django.conf import settings
from django.db import models
from django.db.models import Q

from .fields import EncryptedTextField


class ConnectedAccount(models.Model):
    PLATFORM_CHOICES = [
        ("instagram","Instagram"),("facebook","Facebook Pages"),("x","X"),
        ("linkedin","LinkedIn"),("youtube","YouTube"),("tiktok","TikTok"),
    ]
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    platform = models.CharField(max_length=20, choices=PLATFORM_CHOICES)
    external_account_id = models.CharField(max_length=255)
    display_name = models.CharField(max_length=255)
    credential_ref = models.CharField(max_length=255, blank=True, help_text="Reference to server-side credentials; never store a raw token")
    configured = models.BooleanField(default=False)
    access_token = EncryptedTextField(blank=True, default="")
    refresh_token = EncryptedTextField(blank=True, default="")
    token_expires_at = models.DateTimeField(null=True, blank=True)
    scopes = models.JSONField(default=list, blank=True)
    provider_data = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("owner","platform","external_account_id")


class OAuthState(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    platform = models.CharField(max_length=20, choices=ConnectedAccount.PLATFORM_CHOICES)
    state_hash = models.CharField(max_length=64, unique=True)
    code_verifier = EncryptedTextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)


class Media(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    file = models.FileField(upload_to="uploads/", blank=True)
    original_filename = models.CharField(max_length=255, blank=True)
    content_type = models.CharField(max_length=100, blank=True)
    cloudinary_public_id = models.CharField(max_length=255, blank=True)
    cloudinary_resource_type = models.CharField(max_length=20, blank=True)
    cloudinary_format = models.CharField(max_length=20, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Content(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    source_text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class Draft(models.Model):
    STATUS_CHOICES = [
        ("draft", "Draft"),
        ("scheduled", "Scheduled"),
        ("publishing", "Publishing"),
        ("published", "Published"),
        ("failed", "Failed"),
    ]
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    content = models.ForeignKey(
        Content,
        on_delete=models.CASCADE,
        related_name="platform_posts",
        null=True,
        blank=True,
    )
    account = models.ForeignKey(ConnectedAccount, on_delete=models.CASCADE)
    text = models.TextField(blank=True)
    media = models.ManyToManyField(Media, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="draft")
    scheduled_for = models.DateTimeField(null=True, blank=True)
    external_post_id = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["content", "account"],
                condition=Q(content__isnull=False),
                name="unique_account_content_platform_post",
            )
        ]


class PublishingAttempt(models.Model):
    STATUS_CHOICES = [
        ("queued", "Queued"),
        ("publishing", "Publishing"),
        ("succeeded", "Succeeded"),
        ("failed", "Failed"),
        ("unknown", "Outcome unknown"),
    ]

    draft = models.ForeignKey(
        Draft,
        on_delete=models.CASCADE,
        related_name="publishing_attempts",
    )
    attempt_number = models.PositiveIntegerField()
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="queued")
    error_code = models.CharField(max_length=80, blank=True)
    message = models.TextField(blank=True)
    external_post_id = models.CharField(max_length=255, blank=True)
    safe_to_retry = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["draft", "attempt_number"],
                name="unique_draft_publishing_attempt",
            )
        ]
class MetricSnapshot(models.Model):
    account = models.ForeignKey(ConnectedAccount, on_delete=models.CASCADE)
    collected_at = models.DateTimeField(auto_now_add=True)
    payload = models.JSONField(default=dict)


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
        ConnectedAccount,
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
        SocialInteraction,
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


class ReplyPublicationAttempt(models.Model):
    STATUS_CHOICES = [
        ("publishing", "Publishing"),
        ("succeeded", "Succeeded"),
        ("failed", "Failed"),
        ("unknown", "Outcome unknown"),
    ]

    reply_draft = models.ForeignKey(
        ReplyDraft,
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
        constraints = [
            models.UniqueConstraint(
                fields=["reply_draft", "attempt_number"],
                name="unique_reply_publication_attempt",
            )
        ]
        ordering = ["-attempt_number"]


class AgentConversation(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="social_agent_conversations",
    )
    title = models.CharField(max_length=120)
    messages = models.JSONField(default=list, blank=True)
    is_running = models.BooleanField(default=False)
    run_started_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-id"]


class AgentAction(models.Model):
    STATUS_CHOICES = [
        ("pending", "Pending confirmation"),
        ("completed", "Completed"),
        ("cancelled", "Cancelled"),
    ]

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="social_agent_actions",
    )
    conversation = models.ForeignKey(
        AgentConversation,
        on_delete=models.CASCADE,
        related_name="actions",
    )
    tool_name = models.CharField(max_length=32)
    arguments = models.JSONField(default=dict)
    result = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="pending")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [
            models.Index(
                fields=["owner", "status", "-created_at"],
                name="agent_action_owner_status",
            ),
        ]


class AgentControl(models.Model):
    owner = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="social_agent_control",
    )
    paused = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)
