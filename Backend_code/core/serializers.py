from django.utils import timezone
from rest_framework import serializers

from .models import (
    ConnectedAccount,
    Content,
    Draft,
    Media,
    MetricSnapshot,
    PublishingAttempt,
    ReplyDraft,
    ReplyPreferences,
    ReplyPublicationAttempt,
    SocialInteraction,
)


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)

class AccountSerializer(serializers.ModelSerializer):
    webhook_status = serializers.SerializerMethodField()

    class Meta:
        model = ConnectedAccount
        fields = [
            "id", "platform", "external_account_id", "display_name", "configured",
            "scopes", "token_expires_at", "created_at", "webhook_status",
        ]
        read_only_fields = [
            "platform", "external_account_id", "display_name", "configured",
            "scopes", "token_expires_at", "created_at", "webhook_status",
        ]

    def get_webhook_status(self, account):
        if account.platform not in {"facebook", "instagram"}:
            return None
        return account.provider_data.get("webhook_status", "polling_only")

class MediaSerializer(serializers.ModelSerializer):
    file = serializers.FileField(required=True)
    filename = serializers.SerializerMethodField()

    class Meta:
        model = Media
        fields = ["id", "file", "filename", "content_type", "created_at"]
        read_only_fields = ["owner", "filename", "created_at"]

    def get_filename(self, media):
        return media.original_filename or (media.file.name or "").rsplit("/", 1)[-1]

class DraftSerializer(serializers.ModelSerializer):
    account_name = serializers.CharField(source="account.display_name", read_only=True)
    platform = serializers.CharField(source="account.platform", read_only=True)
    latest_attempt = serializers.SerializerMethodField()

    class Meta:
        model = Draft
        fields = [
            "id",
            "content",
            "account",
            "account_name",
            "platform",
            "text",
            "media",
            "status",
            "scheduled_for",
            "external_post_id",
            "latest_attempt",
        ]
        read_only_fields = [
            "owner",
            "content",
            "account_name",
            "platform",
            "status",
            "external_post_id",
            "latest_attempt",
        ]

    def get_latest_attempt(self, draft):
        attempt = next(iter(draft.publishing_attempts.all()), None)
        return PublishingAttemptSerializer(attempt).data if attempt else None

    def validate_account(self, account):
        if account.owner_id != self.context["request"].user.id:
            raise serializers.ValidationError("You may only use your own accounts.")
        return account

    def validate_media(self, media):
        owner_id = self.context["request"].user.id
        if any(item.owner_id != owner_id for item in media):
            raise serializers.ValidationError("You may only attach your own media.")
        return media

class MetricSerializer(serializers.ModelSerializer):
    class Meta:
        model = MetricSnapshot
        fields = ["account","collected_at","payload"]


class PublishingAttemptSerializer(serializers.ModelSerializer):
    class Meta:
        model = PublishingAttempt
        fields = [
            "id",
            "attempt_number",
            "status",
            "error_code",
            "message",
            "external_post_id",
            "safe_to_retry",
            "created_at",
            "started_at",
            "finished_at",
        ]
        read_only_fields = fields


class ContentSerializer(serializers.ModelSerializer):
    platform_posts = DraftSerializer(many=True, read_only=True)

    class Meta:
        model = Content
        fields = ["id", "source_text", "platform_posts", "created_at", "updated_at"]
        read_only_fields = fields


class PlatformVariantInputSerializer(serializers.Serializer):
    account = serializers.PrimaryKeyRelatedField(
        queryset=ConnectedAccount.objects.none(),
    )
    text = serializers.CharField(min_length=1, max_length=10000)
    media = serializers.PrimaryKeyRelatedField(
        queryset=Media.objects.none(),
        many=True,
        required=False,
    )
    scheduled_for = serializers.DateTimeField(required=False, allow_null=True)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            self.fields["account"].queryset = ConnectedAccount.objects.filter(
                owner=request.user,
            )
            self.fields["media"].child_relation.queryset = Media.objects.filter(
                owner=request.user,
            )

    def validate_account(self, account):
        if not account.configured:
            raise serializers.ValidationError(
                "Only authorized accounts can receive cross-platform posts.",
            )
        return account

    def validate_scheduled_for(self, scheduled_for):
        if scheduled_for is not None and scheduled_for <= timezone.now():
            raise serializers.ValidationError("scheduled_for must be in the future.")
        return scheduled_for


class ContentCreateSerializer(serializers.Serializer):
    source_text = serializers.CharField(min_length=1, max_length=10000)
    variants = PlatformVariantInputSerializer(many=True, allow_empty=False, max_length=10)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            variant_serializer = self.fields["variants"].child
            variant_serializer.fields["account"].queryset = ConnectedAccount.objects.filter(
                owner=request.user,
            )
            variant_serializer.fields["media"].child_relation.queryset = Media.objects.filter(
                owner=request.user,
            )

    def validate_variants(self, variants):
        account_ids = [variant["account"].id for variant in variants]
        if len(account_ids) != len(set(account_ids)):
            raise serializers.ValidationError(
                "Choose each connected account only once.",
            )
        return variants


class PublishRequestSerializer(serializers.Serializer):
    confirm_not_published = serializers.BooleanField(required=False, default=False)


class ContentPublishRequestSerializer(serializers.Serializer):
    confirm_not_published_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        default=list,
    )


class SocialInteractionSerializer(serializers.ModelSerializer):
    platform = serializers.CharField(source="account.platform", read_only=True)
    account_name = serializers.CharField(source="account.display_name", read_only=True)
    reply_draft = serializers.SerializerMethodField()

    class Meta:
        model = SocialInteraction
        fields = [
            "id",
            "account",
            "account_name",
            "platform",
            "interaction_type",
            "external_id",
            "post_id",
            "author",
            "text",
            "occurred_at",
            "is_read",
            "metrics",
            "analysis_status",
            "analysis_result",
            "analysis_model",
            "analysis_error_code",
            "analyzed_at",
            "created_at",
            "reply_draft",
        ]
        read_only_fields = fields

    def get_reply_draft(self, interaction):
        try:
            return ReplyDraftSerializer(interaction.reply_draft).data
        except ReplyDraft.DoesNotExist:
            return None


class ReplyDraftSerializer(serializers.ModelSerializer):
    latest_attempt = serializers.SerializerMethodField()

    class Meta:
        model = ReplyDraft
        fields = [
            "id",
            "text",
            "language",
            "status",
            "safety_status",
            "safety_reason",
            "external_reply_id",
            "approved_at",
            "published_at",
            "updated_at",
            "latest_attempt",
        ]
        read_only_fields = fields

    def get_latest_attempt(self, draft):
        attempt = next(iter(draft.publication_attempts.all()), None)
        return ReplyPublicationAttemptSerializer(attempt).data if attempt else None


class ReplyPublicationAttemptSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReplyPublicationAttempt
        fields = [
            "attempt_number",
            "status",
            "error_code",
            "message",
            "external_reply_id",
            "safe_to_retry",
            "created_at",
            "started_at",
            "finished_at",
        ]
        read_only_fields = fields


class ReplyPreferencesSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReplyPreferences
        fields = ["communication_style", "business_knowledge"]


class ReplyGenerationRequestSerializer(serializers.Serializer):
    language = serializers.CharField(max_length=80, required=False, default="auto")


class ReplyTextSerializer(serializers.Serializer):
    text = serializers.CharField(min_length=1, max_length=4000, trim_whitespace=True)


class ReplyApprovalSerializer(serializers.Serializer):
    confirm_review = serializers.BooleanField(required=False, default=False)
    confirm_sensitive = serializers.BooleanField(required=False, default=False)


class ReplyPublishConfirmationSerializer(serializers.Serializer):
    confirm_not_published = serializers.BooleanField(required=False, default=False)


class AnalyticsReportRequestSerializer(serializers.Serializer):
    days = serializers.IntegerField(min_value=7, max_value=365, required=False, default=30)


class AgentControlSerializer(serializers.Serializer):
    paused = serializers.BooleanField()
