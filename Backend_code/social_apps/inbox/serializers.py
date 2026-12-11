from rest_framework import serializers

from core.models import (
    ReplyDraft,
    ReplyPreferences,
    ReplyPublicationAttempt,
    SocialInteraction,
)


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
