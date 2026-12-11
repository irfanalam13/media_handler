
from django.conf import settings
from django.db import models

from core.fields import EncryptedTextField


class ConnectedAccount(models.Model):
    PLATFORM_CHOICES = [
        ("instagram", "Instagram"),
        ("facebook", "Facebook Pages"),
        ("x", "X"),
        ("linkedin", "LinkedIn"),
        ("youtube", "YouTube"),
        ("tiktok", "TikTok"),
    ]
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    platform = models.CharField(max_length=20, choices=PLATFORM_CHOICES)
    external_account_id = models.CharField(max_length=255)
    display_name = models.CharField(max_length=255)
    credential_ref = models.CharField(
        max_length=255,
        blank=True,
        help_text="Reference to server-side credentials; never store a raw token",
    )
    configured = models.BooleanField(default=False)
    access_token = EncryptedTextField(blank=True, default="")
    refresh_token = EncryptedTextField(blank=True, default="")
    token_expires_at = models.DateTimeField(null=True, blank=True)
    scopes = models.JSONField(default=list, blank=True)
    provider_data = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "core"
        unique_together = ("owner", "platform", "external_account_id")


class OAuthState(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    platform = models.CharField(max_length=20, choices=ConnectedAccount.PLATFORM_CHOICES)
    state_hash = models.CharField(max_length=64, unique=True)
    code_verifier = EncryptedTextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "core"
