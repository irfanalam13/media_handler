import os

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
        import google.generativeai as genai
        genai.configure(api_key=api_key)
        model_name = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
        response = genai.GenerativeModel(model_name).generate_content(
            f"Write an original social media draft. Return only the post copy:\n\n{prompt}"
        )
        text = getattr(response, "text", "").strip()
        if not text:
            return {"available": False, "draft": "", "reason": "Gemini returned no text."}
        return {"available": True, "draft": text, "reason": "Generated content is a draft only."}
    except Exception as exc:
        return {"available": False, "draft": "", "reason": f"Gemini unavailable: {type(exc).__name__}"}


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
