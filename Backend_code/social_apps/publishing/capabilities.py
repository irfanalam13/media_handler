from rest_framework import serializers

from core.integrations import PROVIDERS, get_provider

UNAVAILABLE_FORMATS = {
    "facebook": [
        {
            "format": "story",
            "label": "Story",
            "detail": "Story publishing is not implemented for Facebook Pages in this app.",
        },
    ],
    "linkedin": [
        {
            "format": "story",
            "label": "Story",
            "detail": "The current LinkedIn integration supports feed posts only.",
        },
        {
            "format": "reel",
            "label": "Reel / short video",
            "detail": "The current LinkedIn integration supports feed posts only.",
        },
    ],
    "youtube": [
        {
            "format": "story",
            "label": "Story",
            "detail": "YouTube video uploads do not publish as Stories.",
        },
    ],
    "x": [
        {
            "format": "story",
            "label": "Story",
            "detail": "The current X integration supports feed posts only.",
        },
        {
            "format": "reel",
            "label": "Reel / short video",
            "detail": "The current X integration supports feed posts only.",
        },
    ],
    "tiktok": [
        {
            "format": "story",
            "label": "Story",
            "detail": "TikTok Direct Post publishes video posts, not Stories.",
        },
    ],
}


def publishing_capabilities():
    return [
        {
            "platform": platform,
            "formats": provider().publishing_capabilities(),
            "unavailable_formats": UNAVAILABLE_FORMATS.get(platform, []),
        }
        for platform, provider in PROVIDERS.items()
    ]


def validate_format_media(account, content_format, media, *, require_media=False):
    formats = get_provider(account.platform).publishing_capabilities()
    capability = next(
        (item for item in formats if item["format"] == content_format),
        None,
    )
    if capability is None:
        raise serializers.ValidationError(
            f"{account.platform} does not support {content_format} publishing through this app.",
        )

    media = list(media)
    if require_media and capability["media_required"] and not media:
        raise serializers.ValidationError(
            f"{capability['label']} publishing requires media for {account.platform}.",
        )
    if len(media) > capability["max_media"]:
        raise serializers.ValidationError(
            f"{capability['label']} supports at most {capability['max_media']} media item(s).",
        )

    allowed_types = set(capability["media_types"])
    for asset in media:
        mime_type = asset.content_type.lower()
        media_type = (
            "image" if mime_type.startswith("image/")
            else "video" if mime_type.startswith("video/")
            else "unsupported"
        )
        if media_type not in allowed_types:
            allowed = ", ".join(sorted(allowed_types)) or "text only"
            raise serializers.ValidationError(
                f"{capability['label']} for {account.platform} accepts {allowed} media.",
            )
