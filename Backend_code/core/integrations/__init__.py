from platforms.facebook.providers import FacebookProvider
from platforms.instagram.providers import InstagramProvider
from platforms.linkedin.providers import LinkedInProvider
from platforms.tiktok.providers import TikTokProvider
from platforms.x.providers import XProvider
from platforms.youtube.providers import YouTubeProvider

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
