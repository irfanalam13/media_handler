from rest_framework import serializers

from core.models import ConnectedAccount


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)


class AccountSerializer(serializers.ModelSerializer):
    webhook_status = serializers.SerializerMethodField()

    class Meta:
        model = ConnectedAccount
        fields = [
            "id",
            "platform",
            "external_account_id",
            "display_name",
            "configured",
            "scopes",
            "token_expires_at",
            "created_at",
            "webhook_status",
        ]
        read_only_fields = [
            "platform",
            "external_account_id",
            "display_name",
            "configured",
            "scopes",
            "token_expires_at",
            "created_at",
            "webhook_status",
        ]

    def get_webhook_status(self, account):
        if account.platform not in {"facebook", "instagram"}:
            return None
        return account.provider_data.get("webhook_status", "polling_only")
