
from django.conf import settings
from django.db import models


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
        app_label = "core"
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
        "core.AgentConversation",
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
        app_label = "core"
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

    class Meta:
        app_label = "core"
