from urllib.parse import urlparse

from .base import (
    IntegrationError,
    OAuthProvider,
    ProviderAccount,
    parse_token_payload,
    request_json,
    request_response,
)


class YouTubeProvider(OAuthProvider):
    platform = "youtube"
    display_name = "YouTube"
    authorize_endpoint = "https://accounts.google.com/o/oauth2/v2/auth"
    token_endpoint = "https://oauth2.googleapis.com/token"
    client_id_env = "GOOGLE_CLIENT_ID"
    client_secret_env = "GOOGLE_CLIENT_SECRET"
    redirect_uri_env = "GOOGLE_REDIRECT_URI"
    scopes = (
        "https://www.googleapis.com/auth/youtube.readonly",
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/youtube.force-ssl",
    )

    def extra_authorization_params(self):
        return {"access_type": "offline", "prompt": "consent", "include_granted_scopes": "true"}

    def exchange_code(self, code, *, code_verifier=""):
        payload, _ = request_json(
            "POST",
            self.token_endpoint,
            provider="Google",
            data={
                "code": code,
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "redirect_uri": self.redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        return parse_token_payload(payload, scopes=self.scopes)

    def refresh(self, account):
        payload, _ = request_json(
            "POST",
            self.token_endpoint,
            provider="Google",
            data={
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "refresh_token": account.refresh_token,
                "grant_type": "refresh_token",
            },
        )
        return parse_token_payload(payload, scopes=account.scopes)

    def account_list(self, tokens):
        payload, _ = request_json(
            "GET",
            "https://youtube.googleapis.com/youtube/v3/channels",
            provider="YouTube",
            headers={"Authorization": f"Bearer {tokens.access_token}"},
            params={"part": "id,snippet", "mine": "true", "maxResults": 50},
        )
        channels = payload.get("items")
        if not isinstance(channels, list):
            raise IntegrationError("YouTube returned an invalid channel list.")
        return [
            ProviderAccount(
                platform="youtube",
                external_account_id=str(channel["id"]),
                display_name=str(channel.get("snippet", {}).get("title") or channel["id"]),
                access_token=tokens.access_token,
                refresh_token=tokens.refresh_token,
                expires_in=tokens.expires_in,
                scopes=tokens.scopes,
                provider_data={"channel_id": str(channel["id"])},
            )
            for channel in channels
            if isinstance(channel, dict) and channel.get("id")
        ]

    def publish(self, account, draft):
        media = list(draft.media.all())
        if len(media) != 1 or not media[0].content_type.startswith("video/"):
            raise IntegrationError(
                "YouTube publishing requires exactly one video file.",
                status_code=400,
                code="unsupported_media",
            )
        video = media[0]
        title = next((line.strip() for line in draft.text.splitlines() if line.strip()), "")[:100]
        if not title:
            title = "Video"
        headers = {
            **self.token_headers(account),
            "Content-Type": "application/json",
            "X-Upload-Content-Length": str(video.file.size),
            "X-Upload-Content-Type": video.content_type or "application/octet-stream",
        }
        response = request_response(
            "POST",
            "https://www.googleapis.com/upload/youtube/v3/videos",
            provider="YouTube",
            params={"uploadType": "resumable", "part": "snippet,status"},
            headers=headers,
            json={
                "snippet": {"title": title, "description": draft.text},
                "status": {"privacyStatus": "public"},
            },
        )
        upload_url = response.headers.get("location")
        parsed_url = urlparse(upload_url or "")
        if parsed_url.scheme != "https" or parsed_url.hostname not in {
            "www.googleapis.com",
            "youtube.googleapis.com",
        }:
            raise IntegrationError("YouTube returned an invalid upload URL.")
        try:
            with video.file.open("rb") as video_file:
                uploaded = request_response(
                    "PUT",
                    upload_url,
                    provider="YouTube",
                    timeout=300,
                    headers={
                        "Content-Type": video.content_type or "application/octet-stream",
                        "Content-Length": str(video.file.size),
                    },
                    content=video_file,
                )
                result = uploaded.json()
        except ValueError as exc:
            raise IntegrationError("YouTube returned an invalid upload response.") from exc
        video_id = result.get("id") if isinstance(result, dict) else None
        if not isinstance(video_id, str) or not video_id:
            raise IntegrationError("YouTube did not return a video ID.")
        return video_id

    def list_comments(self, account, post_id):
        payload, _ = request_json(
            "GET",
            "https://youtube.googleapis.com/youtube/v3/commentThreads",
            provider="YouTube",
            headers=self.token_headers(account),
            params={
                "part": "snippet,replies",
                "videoId": post_id,
                "maxResults": 100,
                "textFormat": "plainText",
            },
        )
        threads = payload.get("items")
        if not isinstance(threads, list):
            raise IntegrationError("YouTube returned an invalid comment list.")
        comments = []
        for thread in threads:
            if not isinstance(thread, dict):
                continue
            comment = (thread.get("snippet") or {}).get("topLevelComment") or {}
            snippet = comment.get("snippet") or {}
            if comment.get("id"):
                comments.append(
                    {
                        "id": str(comment["id"]),
                        "text": snippet.get("textDisplay", ""),
                        "author": snippet.get("authorDisplayName", ""),
                        "created_at": snippet.get("publishedAt"),
                    }
                )
        return comments

    def reply_to_comment(self, account, post_id, comment_id, message):
        payload, _ = request_json(
            "POST",
            "https://youtube.googleapis.com/youtube/v3/comments",
            provider="YouTube",
            headers=self.token_headers(account),
            params={"part": "snippet"},
            json={
                "snippet": {
                    "parentId": comment_id,
                    "textOriginal": message,
                }
            },
        )
        comment_id = payload.get("id")
        if not isinstance(comment_id, str) or not comment_id:
            raise IntegrationError("YouTube did not return a reply ID.")
        return comment_id

    def sync_metrics(self, account):
        payload, _ = request_json(
            "GET",
            "https://youtube.googleapis.com/youtube/v3/channels",
            provider="YouTube",
            headers=self.token_headers(account),
            params={
                "part": "statistics",
                "id": account.external_account_id,
                "maxResults": 1,
            },
        )
        channels = payload.get("items")
        if not isinstance(channels, list) or not channels:
            raise IntegrationError("YouTube did not return channel statistics.")
        statistics = channels[0].get("statistics", {})
        if not isinstance(statistics, dict):
            raise IntegrationError("YouTube returned invalid channel statistics.")
        metrics = {}
        for key in ("viewCount", "subscriberCount", "videoCount"):
            value = statistics.get(key)
            if value is not None:
                try:
                    metrics[key] = int(value)
                except (TypeError, ValueError):
                    continue
        return metrics
