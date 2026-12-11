from django.utils import timezone
from rest_framework import serializers

from core.models import ConnectedAccount, Content, Draft, Media, PublishingAttempt
from social_apps.publishing.capabilities import validate_format_media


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
            "content_format",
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

    def validate(self, attrs):
        account = attrs.get("account", self.instance.account if self.instance else None)
        if account:
            content_format = attrs.get(
                "content_format",
                self.instance.content_format if self.instance else "feed",
            )
            media = attrs.get(
                "media",
                list(self.instance.media.all()) if self.instance else [],
            )
            validate_format_media(account, content_format, media)
        return attrs


class ContentSerializer(serializers.ModelSerializer):
    platform_posts = DraftSerializer(many=True, read_only=True)

    class Meta:
        model = Content
        fields = ["id", "source_text", "platform_posts", "created_at", "updated_at"]
        read_only_fields = fields


class PlatformVariantInputSerializer(serializers.Serializer):
    account = serializers.PrimaryKeyRelatedField(queryset=ConnectedAccount.objects.none())
    text = serializers.CharField(max_length=10000, allow_blank=True)
    content_format = serializers.ChoiceField(
        choices=Draft.CONTENT_FORMAT_CHOICES,
        default="feed",
    )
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
            self.fields["account"].queryset = ConnectedAccount.objects.filter(owner=request.user)
            self.fields["media"].child_relation.queryset = Media.objects.filter(owner=request.user)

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

    def validate(self, attrs):
        validate_format_media(
            attrs["account"],
            attrs["content_format"],
            attrs.get("media", []),
        )
        return attrs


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
            raise serializers.ValidationError("Choose each connected account only once.")
        return variants


class PublishRequestSerializer(serializers.Serializer):
    confirm_not_published = serializers.BooleanField(required=False, default=False)


class ContentPublishRequestSerializer(serializers.Serializer):
    confirm_not_published_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        default=list,
    )
