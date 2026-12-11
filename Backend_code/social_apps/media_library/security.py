from urllib.parse import urlencode

from django.core import signing
from django.urls import reverse

PUBLIC_MEDIA_MAX_AGE_SECONDS = 60 * 60
PUBLIC_MEDIA_SIGNING_SALT = "core.public-media"


def signed_public_media_path(media_id):
    token = signing.dumps(media_id, salt=PUBLIC_MEDIA_SIGNING_SALT)
    path = reverse("public-media", kwargs={"media_id": media_id})
    return f"{path}?{urlencode({'token': token})}"


def is_valid_public_media_token(media_id, token):
    try:
        signed_media_id = signing.loads(
            token,
            salt=PUBLIC_MEDIA_SIGNING_SALT,
            max_age=PUBLIC_MEDIA_MAX_AGE_SECONDS,
        )
    except signing.BadSignature:
        return False
    return signed_media_id == media_id
