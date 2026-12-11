from datetime import timedelta
from urllib.parse import urlparse

from core.integrations.base import (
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
        "https://www.googleapis.com/auth/yt-analytics.readonly",
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/youtube.force-ssl",
    )

    def publishing_capabilities(self):
        return [
            {
                "format": "feed",
                "label": "Video post",
                "media_types": ["video"],
                "media_required": True,
                "max_media": 1,
                "detail": "One video upload; the first caption line is the title.",
            },
            {
                "format": "reel",
                "label": "YouTube Short",
                "media_types": ["video"],
                "media_required": True,
                "max_media": 1,
                "detail": "Uses the standard video upload API; YouTube classifies eligible vertical/square videos as Shorts.",
            },
        ]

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
        if draft.content_format not in {"feed", "reel"}:
            raise IntegrationError(
                f"YouTube does not support {draft.content_format} publishing through this app.",
                status_code=501,
                code="capability_unavailable",
            )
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

    def list_posts_page(self, account, cursor=None):
        channel, _ = request_json(
            "GET",
            "https://youtube.googleapis.com/youtube/v3/channels",
            provider="YouTube",
            headers=self.token_headers(account),
            params={"part": "contentDetails", "id": account.external_account_id, "maxResults": 1},
        )
        channels = channel.get("items")
        if not isinstance(channels, list):
            raise IntegrationError("YouTube returned an invalid channel response.")
        if not channels:
            return {"results": [], "next_cursor": None}
        uploads_playlist = (
            (channels[0].get("contentDetails") or {})
            .get("relatedPlaylists", {})
            .get("uploads")
        )
        if not uploads_playlist:
            raise IntegrationError("YouTube did not return the channel uploads playlist.")
        params = {
            "part": "snippet,contentDetails",
            "playlistId": uploads_playlist,
            "maxResults": 50,
        }
        if cursor:
            params["pageToken"] = cursor
        payload, _ = request_json(
            "GET",
            "https://youtube.googleapis.com/youtube/v3/playlistItems",
            provider="YouTube",
            headers=self.token_headers(account),
            params=params,
        )
        items = payload.get("items")
        if not isinstance(items, list):
            raise IntegrationError("YouTube returned an invalid uploads playlist.")
        results = []
        for item in items:
            if not isinstance(item, dict):
                continue
            snippet = item.get("snippet") or {}
            content = item.get("contentDetails") or {}
            resource = snippet.get("resourceId") or {}
            video_id = content.get("videoId") or resource.get("videoId")
            if not video_id:
                continue
            results.append({
                "id": str(video_id),
                "text": snippet.get("description") or "",
                "title": snippet.get("title") or "",
                "media_type": "video",
                "permalink": f"https://www.youtube.com/watch?v={video_id}",
                "created_at": content.get("videoPublishedAt") or snippet.get("publishedAt"),
            })
        return {"results": results, "next_cursor": payload.get("nextPageToken")}

    def list_comments(self, account, post_id):
        return self.list_comments_page(account, post_id)["results"]

    def list_comments_page(self, account, post_id, cursor=None):
        params = {
            "part": "snippet,replies",
            "videoId": post_id,
            "maxResults": 100,
            "textFormat": "plainText",
        }
        if cursor:
            params["pageToken"] = cursor
        payload, _ = request_json(
            "GET",
            "https://youtube.googleapis.com/youtube/v3/commentThreads",
            provider="YouTube",
            headers=self.token_headers(account),
            params=params,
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
        return {"results": comments, "next_cursor": payload.get("nextPageToken")}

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

    def sync_view_analytics(self, account, *, start_date, end_date, post_ids):
        analytics_scope = "https://www.googleapis.com/auth/youtube.readonly"
        history = []
        status = "available"
        detail = ""
        if analytics_scope not in account.scopes:
            status = "requires_reconnect"
            detail = "Reconnect this YouTube account and grant youtube.readonly."
        else:
            # YouTube Analytics reports can lag by up to 48 hours.
            report_end = end_date - timedelta(days=2)
            if report_end >= start_date:
                try:
                    payload, _ = request_json(
                        "GET",
                        "https://youtubeanalytics.googleapis.com/v2/reports",
                        provider="YouTube Analytics",
                        headers=self.token_headers(account),
                        params={
                            "ids": "channel==MINE",
                            "startDate": start_date.isoformat(),
                            "endDate": report_end.isoformat(),
                            "metrics": "views",
                            "dimensions": "day",
                            "sort": "day",
                        },
                    )
                except IntegrationError as exc:
                    status = "unavailable"
                    detail = str(exc)
                else:
                    rows = payload.get("rows", [])
                    if not isinstance(rows, list):
                        raise IntegrationError("YouTube Analytics returned invalid daily rows.")
                    for row in rows:
                        if (
                            isinstance(row, list)
                            and len(row) >= 2
                            and isinstance(row[0], str)
                            and isinstance(row[1], (int, float))
                            and not isinstance(row[1], bool)
                        ):
                            history.append({"date": row[0], "views": int(row[1])})
            else:
                status = "unavailable"
                detail = "YouTube Analytics has not published data for the selected date yet."

        post_views = []
        post_status = "unsupported"
        post_detail = "YouTube post totals require the youtube.readonly scope."
        if "https://www.googleapis.com/auth/youtube.readonly" in account.scopes and post_ids:
            ids = [str(post_id) for post_id in post_ids[:50] if str(post_id)]
            try:
                payload, _ = request_json(
                    "GET",
                    "https://youtube.googleapis.com/youtube/v3/videos",
                    provider="YouTube",
                    headers=self.token_headers(account),
                    params={"part": "statistics", "id": ",".join(ids), "maxResults": 50},
                )
            except IntegrationError as exc:
                post_status = "unavailable"
                post_detail = str(exc)
            else:
                items = payload.get("items")
                if not isinstance(items, list):
                    raise IntegrationError("YouTube returned invalid video statistics.")
                for item in items:
                    if not isinstance(item, dict) or not item.get("id"):
                        continue
                    statistics = item.get("statistics")
                    views = statistics.get("viewCount") if isinstance(statistics, dict) else None
                    if isinstance(views, str) and views.isdigit():
                        post_views.append({"post_id": str(item["id"]), "views": int(views)})
                    elif isinstance(views, int) and not isinstance(views, bool):
                        post_views.append({"post_id": str(item["id"]), "views": views})
                post_status = "available"
                if len(post_views) < len(ids):
                    post_status = "partial"
                post_detail = (
                    f"Lifetime views collected for {len(post_views)} of {len(ids)} recent discovered videos."
                )

        return {
            "status": status,
            "source": "YouTube Analytics API: daily views",
            "detail": detail,
            "history": history,
            "post_views": post_views,
            "post_source": "YouTube Data API: statistics.viewCount",
            "post_status": post_status,
            "post_detail": post_detail,
            "freshness_lag_days": 2,
        }
