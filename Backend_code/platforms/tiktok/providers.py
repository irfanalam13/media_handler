import math
import os
from urllib.parse import urlencode, urlparse

from core.integrations.base import (
    IntegrationError,
    OAuthProvider,
    ProviderAccount,
    parse_token_payload,
    request_json,
    request_response,
)


class TikTokProvider(OAuthProvider):
    platform = "tiktok"
    display_name = "TikTok"
    authorize_endpoint = "https://www.tiktok.com/v2/auth/authorize/"
    token_endpoint = "https://open.tiktokapis.com/v2/oauth/token/"
    client_id_env = "TIKTOK_CLIENT_KEY"
    client_secret_env = "TIKTOK_CLIENT_SECRET"
    redirect_uri_env = "TIKTOK_REDIRECT_URI"
    scopes = ("user.info.basic", "video.list", "video.publish", "video.upload")

    def publishing_capabilities(self):
        return [
            {
                "format": "feed",
                "label": "Video post",
                "media_types": ["video"],
                "media_required": True,
                "max_media": 1,
                "detail": "One video published through TikTok Direct Post; privacy defaults to SELF_ONLY.",
            },
            {
                "format": "reel",
                "label": "Short video",
                "media_types": ["video"],
                "media_required": True,
                "max_media": 1,
                "detail": "Uses TikTok's standard video Direct Post API; there is no separate Reel endpoint and privacy defaults to SELF_ONLY.",
            },
        ]

    def check_configuration(self):
        super().check_configuration()
        if urlparse(self.redirect_uri).scheme != "https":
            raise IntegrationError(
                "TIKTOK_REDIRECT_URI must use HTTPS.",
                status_code=503,
                code="provider_not_configured",
            )

    def authorization_url(self, *, state, code_verifier=""):
        self.check_configuration()
        return f"{self.authorize_endpoint}?{urlencode({
            'client_key': self.client_id,
            'response_type': 'code',
            'scope': ','.join(self.scopes),
            'redirect_uri': self.redirect_uri,
            'state': state,
        })}"

    def exchange_code(self, code, *, code_verifier=""):
        payload, _ = request_json(
            "POST",
            self.token_endpoint,
            provider="TikTok",
            data={
                "client_key": self.client_id,
                "client_secret": self.client_secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": self.redirect_uri,
            },
        )
        self._check_api_error(payload)
        return parse_token_payload(payload, scopes=self.scopes)

    def refresh(self, account):
        payload, _ = request_json(
            "POST",
            self.token_endpoint,
            provider="TikTok",
            data={
                "client_key": self.client_id,
                "client_secret": self.client_secret,
                "grant_type": "refresh_token",
                "refresh_token": account.refresh_token,
            },
        )
        self._check_api_error(payload)
        return parse_token_payload(payload, scopes=account.scopes)

    def account_list(self, tokens):
        payload, _ = request_json(
            "GET",
            "https://open.tiktokapis.com/v2/user/info/",
            provider="TikTok",
            headers={"Authorization": f"Bearer {tokens.access_token}"},
            params={"fields": "open_id,display_name,avatar_url"},
        )
        self._check_api_error(payload)
        data = payload.get("data")
        user = data.get("user") if isinstance(data, dict) else None
        if not isinstance(user, dict) or not user.get("open_id"):
            raise IntegrationError("TikTok did not return an authenticated creator.")
        return [
            ProviderAccount(
                platform="tiktok",
                external_account_id=str(user["open_id"]),
                display_name=str(user.get("display_name") or user["open_id"]),
                access_token=tokens.access_token,
                refresh_token=tokens.refresh_token,
                expires_in=tokens.expires_in,
                scopes=tokens.scopes,
                provider_data={"avatar_url": user.get("avatar_url", "")},
            )
        ]

    def list_posts_page(self, account, cursor=None):
        body = {"max_count": 20}
        if cursor:
            try:
                body["cursor"] = int(cursor)
            except (TypeError, ValueError) as exc:
                raise IntegrationError("TikTok returned an invalid video cursor.") from exc
        payload, _ = request_json(
            "POST",
            "https://open.tiktokapis.com/v2/video/list/",
            provider="TikTok",
            headers={
                **self.token_headers(account),
                "Content-Type": "application/json; charset=UTF-8",
            },
            params={
                "fields": "id,title,video_description,create_time,share_url,view_count",
            },
            json=body,
        )
        error = payload.get("error") if isinstance(payload, dict) else None
        if isinstance(error, dict) and error.get("code") == "scope_not_authorized":
            raise IntegrationError(
                "TikTok video discovery requires video.list. Enable that product permission and reconnect the account.",
                status_code=403,
                code="missing_scope",
            )
        self._check_api_error(payload)
        data = payload.get("data")
        videos = data.get("videos") if isinstance(data, dict) else None
        if not isinstance(videos, list):
            raise IntegrationError("TikTok returned an invalid video list.")
        results = [
            {
                "id": str(video["id"]),
                "text": video.get("video_description") or "",
                "title": video.get("title") or "",
                "media_type": "video",
                "permalink": video.get("share_url") or "",
                "created_at": video.get("create_time"),
                "metrics": (
                    {"view_count": int(video["view_count"])}
                    if isinstance(video.get("view_count"), int)
                    and not isinstance(video.get("view_count"), bool)
                    else {}
                ),
            }
            for video in videos
            if isinstance(video, dict) and video.get("id")
        ]
        next_cursor = data.get("cursor") if data.get("has_more") else None
        return {
            "results": results,
            "next_cursor": str(next_cursor) if next_cursor is not None else None,
        }

    def sync_view_analytics(self, account, *, start_date, end_date, post_ids):
        requested = {str(post_id) for post_id in post_ids[:50]}
        post_views = []
        cursor = None
        for _ in range(10):
            page = self.list_posts_page(account, cursor=cursor)
            for post in page["results"]:
                metrics = post.get("metrics")
                views = metrics.get("view_count") if isinstance(metrics, dict) else None
                if post["id"] in requested and isinstance(views, int):
                    post_views.append({"post_id": post["id"], "views": views})
            cursor = page.get("next_cursor")
            if not cursor or requested.issubset({item["post_id"] for item in post_views}):
                break

        collected = len(post_views)
        return {
            "status": "unsupported",
            "detail": "TikTok does not provide daily account views through this video-list integration.",
            "source": "TikTok Display API: video view_count",
            "history": [],
            "post_views": post_views,
            "post_source": "TikTok Display API: video view_count",
            "post_status": (
                "no_discovered_posts"
                if not requested
                else "available"
                if collected == len(requested)
                else "partial"
            ),
            "post_detail": (
                f"Lifetime views collected for {collected} of up to {len(requested)} recent discovered videos."
            ),
        }

    def publish(self, account, draft):
        if draft.content_format not in {"feed", "reel"}:
            raise IntegrationError(
                f"TikTok does not support {draft.content_format} publishing through this app.",
                status_code=501,
                code="capability_unavailable",
            )
        media = list(draft.media.all())
        if len(media) != 1 or not media[0].content_type.startswith("video/"):
            raise IntegrationError(
                "TikTok publishing requires exactly one video file.",
                status_code=400,
                code="unsupported_media",
            )
        video = media[0]
        creator_payload, _ = request_json(
            "POST",
            "https://open.tiktokapis.com/v2/post/publish/creator_info/query/",
            provider="TikTok",
            headers={
                **self.token_headers(account),
                "Content-Type": "application/json; charset=UTF-8",
            },
            json={},
        )
        self._check_api_error(creator_payload)
        creator_data = creator_payload.get("data")
        creator = creator_data.get("creator_info") if isinstance(creator_data, dict) else None
        privacy_options = creator.get("privacy_level_options") if isinstance(creator, dict) else None
        if not isinstance(privacy_options, list) or not privacy_options:
            raise IntegrationError("TikTok did not return available creator privacy settings.")
        privacy_level = os.getenv("TIKTOK_PRIVACY_LEVEL", "SELF_ONLY").strip()
        if privacy_level not in privacy_options:
            raise IntegrationError(
                "TIKTOK_PRIVACY_LEVEL must match a privacy option returned by TikTok.",
                status_code=400,
                code="invalid_privacy_level",
            )

        total_size = video.file.size
        if total_size <= 0:
            raise IntegrationError(
                "TikTok cannot publish an empty video file.",
                status_code=400,
                code="unsupported_media",
            )
        chunk_size = min(10 * 1024 * 1024, total_size)
        total_chunks = math.ceil(total_size / chunk_size)
        init_payload, _ = request_json(
            "POST",
            "https://open.tiktokapis.com/v2/post/publish/video/init/",
            provider="TikTok",
            headers={
                **self.token_headers(account),
                "Content-Type": "application/json; charset=UTF-8",
            },
            json={
                "post_info": {
                    "title": draft.text[:2200],
                    "privacy_level": privacy_level,
                    "disable_comment": False,
                    "disable_duet": False,
                    "disable_stitch": False,
                },
                "source_info": {
                    "source": "FILE_UPLOAD",
                    "video_size": total_size,
                    "chunk_size": chunk_size,
                    "total_chunk_count": total_chunks,
                },
            },
        )
        self._check_api_error(init_payload)
        data = init_payload.get("data")
        upload_url = data.get("upload_url") if isinstance(data, dict) else None
        publish_id = data.get("publish_id") if isinstance(data, dict) else None
        parsed_url = urlparse(upload_url or "")
        if (
            parsed_url.scheme != "https"
            or not parsed_url.hostname
            or parsed_url.hostname != "open-upload.tiktokapis.com"
        ):
            raise IntegrationError("TikTok returned an invalid upload URL.")
        if not publish_id:
            raise IntegrationError("TikTok did not return a publishing ID.")

        with video.file.open("rb") as source:
            start = 0
            while start < total_size:
                chunk = source.read(min(chunk_size, total_size - start))
                end = start + len(chunk) - 1
                upload_response = request_response(
                    "PUT",
                    upload_url,
                    provider="TikTok",
                    timeout=120,
                    headers={
                        "Content-Type": video.content_type or "video/mp4",
                        "Content-Length": str(len(chunk)),
                        "Content-Range": f"bytes {start}-{end}/{total_size}",
                    },
                    content=chunk,
                )
                if upload_response.status_code not in {200, 201, 206}:
                    raise IntegrationError("TikTok rejected a video upload chunk.")
                start = end + 1
        return str(publish_id)

    @staticmethod
    def _check_api_error(payload):
        if not isinstance(payload, dict):
            raise IntegrationError("TikTok returned an invalid response.")
        error = payload.get("error")
        if isinstance(error, dict) and error.get("code") not in (None, "", "ok"):
            raise IntegrationError(
                f"TikTok rejected the request ({error.get('code')}).",
                code="provider_rejected_request",
            )
