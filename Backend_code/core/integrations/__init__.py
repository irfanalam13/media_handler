from .linkedin import LinkedInProvider
from .meta import FacebookProvider, InstagramProvider
from .tiktok import TikTokProvider
from .x import XProvider
from .youtube import YouTubeProvider

PROVIDERS = {
    "facebook": FacebookProvider,
    "instagram": InstagramProvider,
    "linkedin": LinkedInProvider,
    "tiktok": TikTokProvider,
    "x": XProvider,
    "youtube": YouTubeProvider,
}


def get_provider(platform):
    provider_class = PROVIDERS.get(platform)
    if provider_class is None:
        raise ValueError(f"Unsupported social platform: {platform}")
    return provider_class()
