import logging
import os

logger = logging.getLogger(__name__)

PLATFORM_CAPTION_GUIDANCE = {
    "facebook": (
        "Write a clear, friendly Facebook post. Keep it natural and text-first; do not "
        "assume media is attached. Use hashtags only when they genuinely help."
    ),
    "instagram": (
        "Write a visually oriented Instagram caption with a strong opening, readable "
        "line breaks, and up to five relevant hashtags. Do not invent details about an "
        "image or video."
    ),
    "linkedin": (
        "Write a professional, useful LinkedIn post with a clear point and a natural "
        "call to action when appropriate. Avoid hype and use at most three relevant hashtags."
    ),
    "x": (
        "Write a concise X post of no more than 280 characters, including hashtags. "
        "Keep it direct and conversational."
    ),
    "youtube": (
        "Format for a YouTube video: make the first line a concise video title of at most "
        "100 characters, then add a useful description on following lines. Do not invent "
        "video details that were not supplied."
    ),
    "tiktok": (
        "Write a short TikTok video caption with a strong hook and a few relevant "
        "hashtags. Do not invent video details that were not supplied."
    ),
}


def generate_draft(prompt: str) -> dict:
    """Generate a draft using Gemini only when GEMINI_API_KEY is configured."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return {"available": False, "draft": "", "reason": "GEMINI_API_KEY is not configured."}
    try:
        from google import genai

        model_name = os.getenv("GEMINI_MODEL", "").strip() or "gemini-3.6-flash"
        if model_name in {"gemini-2.0-flash", "gemini-2.0-flash-001"}:
            logger.warning(
                "Configured Gemini model %s is retired; using gemini-3.6-flash for drafts",
                model_name,
            )
            model_name = "gemini-3.6-flash"
        client = genai.Client(api_key=api_key)
        response = client.interactions.create(
            model=model_name,
            input=f"Write an original social media draft. Return only the post copy:\n\n{prompt}",
        )
        text = (getattr(response, "output_text", "") or "").strip()
        if not text:
            return {"available": False, "draft": "", "reason": "Gemini returned no text."}
        return {"available": True, "draft": text, "reason": "Generated content is a draft only."}
    except Exception as exc:
        logger.warning("Gemini draft generation failed (%s)", type(exc).__name__)
        return {
            "available": False,
            "draft": "",
            "reason": (
                f"Gemini unavailable: {type(exc).__name__}. "
                "Check GEMINI_MODEL and the Gemini API key."
            ),
        }


def generate_platform_draft(prompt: str, platform: str) -> dict:
    guidance = PLATFORM_CAPTION_GUIDANCE.get(platform)
    if not guidance:
        return {
            "available": False,
            "draft": "",
            "reason": "Platform-specific caption generation is unavailable.",
        }
    return generate_draft(
        f"{guidance}\n\nAdapt this original content without changing its meaning:\n{prompt}"
    )
