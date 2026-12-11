
from django.conf import settings
from django.db import models
from django.db.models import Q


class Content(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    source_text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "core"


class Draft(models.Model):
    CONTENT_FORMAT_CHOICES = [
        ("feed", "Feed"),
        ("story", "Story"),
        ("reel", "Reel / short video"),
    ]
    STATUS_CHOICES = [
        ("draft", "Draft"),
        ("scheduled", "Scheduled"),
        ("publishing", "Publishing"),
        ("published", "Published"),
        ("failed", "Failed"),
    ]
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    content = models.ForeignKey(
        "core.Content",
        on_delete=models.CASCADE,
        related_name="platform_posts",
        null=True,
        blank=True,
    )
    account = models.ForeignKey("core.ConnectedAccount", on_delete=models.CASCADE)
    text = models.TextField(blank=True)
    content_format = models.CharField(
        max_length=16,
        choices=CONTENT_FORMAT_CHOICES,
        default="feed",
    )
    media = models.ManyToManyField("core.Media", blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="draft")
    scheduled_for = models.DateTimeField(null=True, blank=True)
    external_post_id = models.CharField(max_length=255, blank=True)

    class Meta:
        app_label = "core"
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
        "core.Draft",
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
        app_label = "core"
        constraints = [
            models.UniqueConstraint(
                fields=["draft", "attempt_number"],
                name="unique_draft_publishing_attempt",
            )
        ]
