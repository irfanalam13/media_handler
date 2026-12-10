from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import models


def get_token_cipher():
    key = getattr(settings, "SOCIAL_TOKEN_ENCRYPTION_KEY", "")
    if not key:
        raise ImproperlyConfigured(
            "SOCIAL_TOKEN_ENCRYPTION_KEY must be configured before connecting accounts."
        )
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise ImproperlyConfigured(
            "SOCIAL_TOKEN_ENCRYPTION_KEY must be a valid Fernet key."
        ) from exc


class EncryptedTextField(models.TextField):
    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        if not value:
            return value
        return get_token_cipher().encrypt(value.encode("utf-8")).decode("ascii")

    def from_db_value(self, value, expression, connection):
        if not value:
            return value
        try:
            return get_token_cipher().decrypt(value.encode("ascii")).decode("utf-8")
        except (InvalidToken, UnicodeDecodeError) as exc:
            raise ImproperlyConfigured(
                "Could not decrypt a stored social token; check SOCIAL_TOKEN_ENCRYPTION_KEY."
            ) from exc

    def value_to_string(self, obj):
        value = self.value_from_object(obj)
        if not value:
            return value
        return get_token_cipher().encrypt(value.encode("utf-8")).decode("ascii")
