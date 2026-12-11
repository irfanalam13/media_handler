import os
from datetime import datetime, time, timedelta, timezone

from core.integrations.base import IntegrationError, ProviderAccount, request_json
from platforms.meta import MetaProvider
from social_apps.media_library.services import CloudinaryMediaError, signed_cloudinary_delivery_url


class FacebookProvider(MetaProvider):
    platform = "facebook"
    display_name = "Facebook Pages"
    redirect_uri_env = "META_FACEBOOK_REDIRECT_URI"
    scopes = (
        "pages_show_list",
        "pages_read_engagement",
        "read_insights",
        "pages_manage_metadata",
        "pages_manage_posts",
        "pages_manage_engagement",
    )

    def publishing_capabilities(self):
        return [
            {
                "format": "feed",
                "label": "Feed post",
                "media_types": ["image"],
                "media_required": False,
                "max_media": 1,
                "detail": "Text post or one Cloudinary-hosted image.",
            },
            {
                "format": "reel",
                "label": "Reel",
                "media_types": ["video"],
                "media_required": True,
                "max_media": 1,
                "detail": "One MP4, 3-90 seconds, vertical 9:16 recommended; public Page audience, Meta disclosure, and a 30-per-24-hour limit apply.",
            },
        ]

    def account_list(self, tokens):
        return [
            ProviderAccount(
                platform=self.platform,
                external_account_id=str(page["id"]),
                display_name=str(page.get("name") or page["id"]),
                access_token=page["access_token"],
                scopes=tokens.scopes,
                provider_data={"page_id": str(page["id"])},
            )
            for page in self.page_accounts(tokens)
        ]

    def publish(self, account, draft):
        media = list(draft.media.all())
        if draft.content_format == "reel":
            return self._publish_reel(account, draft, media)
        if draft.content_format != "feed":
            raise IntegrationError(
                f"Facebook Pages does not support {draft.content_format} publishing through this app.",
                status_code=501,
                code="capability_unavailable",
            )
        if not media:
            payload, _ = request_json(
                "POST",
                f"{self.graph_url}/{account.external_account_id}/feed",
                provider="Facebook",
                headers=self.token_headers(account),
                data={"message": draft.text},
            )
            return self.post_id(payload)
        if len(media) != 1 or not media[0].content_type.lower().startswith("image/"):
            raise IntegrationError("Facebook feed posts support text or one image.")
        image_url = self._media_url(media[0])
        payload, _ = request_json(
            "POST",
            f"{self.graph_url}/{account.external_account_id}/photos",
            provider="Facebook",
            headers=self.token_headers(account),
            data={"url": image_url, "caption": draft.text},
        )
        return self.post_id(payload)

    def _publish_reel(self, account, draft, media):
        if (
            len(media) != 1
            or media[0].content_type.lower() != "video/mp4"
            or not media[0].cloudinary_public_id
        ):
            raise IntegrationError(
                "Facebook Reels require one MP4 uploaded to Cloudinary.",
                status_code=400,
                code="unsupported_media",
            )
        video_url = self._media_url(media[0])
        headers = self.token_headers(account)
        started, _ = request_json(
            "POST",
            f"{self.graph_url}/{account.external_account_id}/video_reels",
            provider="Facebook",
            headers=headers,
            data={"upload_phase": "start"},
        )
        video_id = started.get("video_id")
        if not isinstance(video_id, str) or not video_id:
            raise IntegrationError("Facebook did not return a Reel upload ID.")

        uploaded, _ = request_json(
            "POST",
            f"https://rupload.facebook.com/video-upload/{self.graph_url.rsplit('/', 1)[-1]}/{video_id}",
            provider="Facebook",
            headers={
                "Authorization": f"OAuth {self.access_token_for(account)}",
                "file_url": video_url,
            },
        )
        if uploaded.get("success") is not True:
            raise IntegrationError("Facebook did not confirm the Reel upload.")

        finished, _ = request_json(
            "POST",
            f"{self.graph_url}/{account.external_account_id}/video_reels",
            provider="Facebook",
            headers=headers,
            data={
                "upload_phase": "finish",
                "video_id": video_id,
                "video_state": "PUBLISHED",
                "description": draft.text,
            },
        )
        if finished.get("success") is not True:
            raise IntegrationError("Facebook did not confirm Reel publication.")
        return video_id

    @staticmethod
    def _media_url(media):
        if not media.cloudinary_public_id:
            raise IntegrationError(
                "This media is stored locally. Re-upload it after configuring Cloudinary.",
                status_code=400,
                code="unsupported_media",
            )
        try:
            return signed_cloudinary_delivery_url(
                media,
                os.getenv("PUBLIC_MEDIA_BASE_URL", "").strip(),
            )
        except CloudinaryMediaError as exc:
            raise IntegrationError(
                str(exc),
                status_code=503,
                code="provider_not_configured",
            ) from exc

    def list_comments(self, account, post_id):
        return self.list_comments_page(account, post_id)["results"]

    def list_comments_page(self, account, post_id, cursor=None):
        params = {"fields": "id,message,from,created_time", "limit": 100}
        if cursor:
            params["after"] = cursor
        payload, _ = request_json(
            "GET",
            f"{self.graph_url}/{post_id}/comments",
            provider="Facebook",
            headers=self.token_headers(account),
            params=params,
        )
        comments = payload.get("data")
        if not isinstance(comments, list):
            raise IntegrationError("Meta returned an invalid comment list.")
        paging = payload.get("paging") or {}
        cursors = paging.get("cursors") or {}
        return {
            "results": [
            {
                "id": str(comment["id"]),
                "text": comment.get("message") or "",
                "author": (comment.get("from") or {}).get("name") or "",
                "created_at": comment.get("created_time"),
            }
            for comment in comments
            if isinstance(comment, dict) and comment.get("id")
            ],
            "next_cursor": cursors.get("after") if paging.get("next") else None,
        }

    def list_posts_page(self, account, cursor=None):
        params = {
            "fields": "id,message,created_time,permalink_url,attachments{media_type,type}",
            "limit": 100,
        }
        if cursor:
            params["after"] = cursor
        payload, _ = request_json(
            "GET",
            f"{self.graph_url}/{account.external_account_id}/posts",
            provider="Facebook",
            headers=self.token_headers(account),
            params=params,
        )
        posts = payload.get("data")
        if not isinstance(posts, list):
            raise IntegrationError("Meta returned an invalid Page post list.")
        paging = payload.get("paging") or {}
        cursors = paging.get("cursors") or {}
        return {
            "results": [
                {
                    "id": str(post["id"]),
                    "text": post.get("message") or "",
                    "media_type": self._post_media_type(post),
                    "permalink": post.get("permalink_url") or "",
                    "created_at": post.get("created_time"),
                }
                for post in posts
                if isinstance(post, dict) and post.get("id")
            ],
            "next_cursor": cursors.get("after") if paging.get("next") else None,
        }

    @staticmethod
    def _post_media_type(post):
        attachments = (post.get("attachments") or {}).get("data") or []
        if not attachments:
            return "text"
        media_type = attachments[0].get("media_type") or attachments[0].get("type")
        return str(media_type or "post")[:50]

    def reply_to_comment(self, account, post_id, comment_id, message):
        payload, _ = request_json(
            "POST",
            f"{self.graph_url}/{comment_id}/comments",
            provider="Facebook",
            headers=self.token_headers(account),
            data={"message": message},
        )
        return self.comment_reply_id(payload)

    def sync_metrics(self, account):
        payload, _ = request_json(
            "GET",
            f"{self.graph_url}/{account.external_account_id}",
            provider="Facebook",
            headers=self.token_headers(account),
            params={"fields": "id,name,fan_count,followers_count"},
        )
        return {
            key: value
            for key, value in payload.items()
            if key in {"followers_count", "fan_count"} and isinstance(value, (int, float))
        }

    def sync_view_analytics(self, account, *, start_date, end_date, post_ids):
        if "read_insights" not in account.scopes:
            return {
                "status": "requires_reconnect",
                "detail": "Reconnect this Page and grant the read_insights permission.",
                "history": [],
                "post_views": [],
            }

        values = []
        current_start = start_date
        while current_start <= end_date:
            current_end = min(current_start + timedelta(days=89), end_date)
            since = datetime.combine(current_start, time.min, tzinfo=timezone.utc)
            until = datetime.combine(
                current_end + timedelta(days=1),
                time.min,
                tzinfo=timezone.utc,
            ) - timedelta(seconds=1)
            payload, _ = request_json(
                "GET",
                f"{self.graph_url}/{account.external_account_id}/insights",
                provider="Facebook",
                headers=self.token_headers(account),
                params={
                    "metric": "page_media_view",
                    "period": "day",
                    "since": int(since.timestamp()),
                    "until": int(until.timestamp()),
                },
            )
            metrics = payload.get("data")
            if not isinstance(metrics, list):
                raise IntegrationError("Meta returned an invalid Page Insights response.")
            for metric in metrics:
                if not isinstance(metric, dict) or metric.get("name") != "page_media_view":
                    continue
                rows = metric.get("values")
                if not isinstance(rows, list):
                    continue
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    value = row.get("value")
                    end_time = row.get("end_time")
                    if isinstance(value, (int, float)) and not isinstance(value, bool) and isinstance(end_time, str):
                        values.append({"date": end_time[:10], "views": int(value)})
            current_start = current_end + timedelta(days=1)

        deduplicated = {item["date"]: item["views"] for item in values}
        return {
            "status": "available",
            "source": "Meta Page Insights: page_media_view",
            "history": [
                {"date": date, "views": count}
                for date, count in sorted(deduplicated.items())
            ],
            "post_views": [],
            "post_status": "unsupported",
            "post_detail": "Post-level view totals are not available through this Page Insights integration.",
        }

    def subscribe_webhook(self, account):
        payload, _ = request_json(
            "POST",
            f"{self.graph_url}/{account.external_account_id}/subscribed_apps",
            provider="Facebook",
            headers=self.token_headers(account),
            data={"subscribed_fields": "feed"},
        )
        return self.confirm_webhook_subscription(payload)
