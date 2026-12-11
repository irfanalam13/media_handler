import os
import time
from datetime import datetime, timedelta, timezone
from datetime import time as datetime_time

from core.integrations.base import (
    IntegrationError,
    ProviderAccount,
    request_json,
)
from platforms.meta import MetaProvider
from social_apps.media_library.services import (
    CloudinaryMediaError,
    signed_cloudinary_delivery_url,
)


class InstagramProvider(MetaProvider):
    platform = "instagram"
    display_name = "Instagram"
    redirect_uri_env = "META_INSTAGRAM_REDIRECT_URI"
    scopes = (
        "pages_show_list",
        "pages_read_engagement",
        "instagram_manage_insights",
        "pages_manage_metadata",
        "instagram_basic",
        "instagram_content_publish",
        "instagram_manage_comments",
    )

    def publishing_capabilities(self):
        return [
            {
                "format": "feed",
                "label": "Feed post",
                "media_types": ["image", "video"],
                "media_required": True,
                "max_media": 1,
                "detail": "One JPEG image or MP4/MOV video. Media must be on Cloudinary.",
            },
            {
                "format": "story",
                "label": "Story",
                "media_types": ["image", "video"],
                "media_required": True,
                "max_media": 1,
                "detail": "One JPEG image or MP4/MOV video. Instagram professional account required.",
            },
            {
                "format": "reel",
                "label": "Reel",
                "media_types": ["video"],
                "media_required": True,
                "max_media": 1,
                "detail": "One MP4/MOV video. Use a vertical 9:16 video for best results.",
            },
        ]

    def account_list(self, tokens):
        accounts = []
        for page in self.page_accounts(tokens):
            instagram = page.get("instagram_business_account")
            if not isinstance(instagram, dict) or not instagram.get("id"):
                continue
            page_id = str(page["id"])
            instagram_id = str(instagram["id"])
            accounts.append(
                ProviderAccount(
                    platform=self.platform,
                    external_account_id=instagram_id,
                    display_name=str(instagram.get("username") or page.get("name") or instagram_id),
                    access_token=page["access_token"],
                    scopes=tokens.scopes,
                    provider_data={
                        "page_id": page_id,
                        "instagram_account_id": instagram_id,
                    },
                )
            )
        return accounts

    def publish(self, account, draft):
        media = list(draft.media.all())
        if len(media) != 1:
            raise IntegrationError(
                "Instagram publishing requires exactly one image or video.",
                status_code=400,
                code="unsupported_media",
            )
        asset = media[0]
        content_type = asset.content_type.lower()
        if content_type not in {"image/jpeg", "image/jpg"} and content_type not in {
            "video/mp4",
            "video/quicktime",
        }:
            raise IntegrationError(
                "Instagram supports JPEG images or video for this publishing flow.",
                status_code=400,
                code="unsupported_media",
            )
        if draft.content_format == "reel" and not content_type.startswith("video/"):
            raise IntegrationError("Instagram Reels require a video.")
        if draft.content_format not in {"feed", "story", "reel"}:
            raise IntegrationError(
                f"Instagram does not support {draft.content_format} publishing through this app.",
                status_code=501,
                code="capability_unavailable",
            )
        if not asset.cloudinary_public_id:
            raise IntegrationError(
                "This media is stored locally. Re-upload it after configuring Cloudinary before Instagram publishing.",
                status_code=400,
                code="unsupported_media",
            )
        public_base = os.getenv("PUBLIC_MEDIA_BASE_URL", "").strip()
        try:
            media_url = signed_cloudinary_delivery_url(asset, public_base)
        except CloudinaryMediaError as exc:
            raise IntegrationError(
                str(exc),
                status_code=503,
                code="provider_not_configured",
            ) from exc

        headers = self.token_headers(account)
        media_type = {
            "story": "STORIES",
            "reel": "REELS",
        }.get(draft.content_format)
        if draft.content_format == "feed" and content_type.startswith("video/"):
            media_type = "VIDEO"
        media_params = {
            "video_url" if content_type.startswith("video/") else "image_url": media_url,
        }
        if media_type:
            media_params["media_type"] = media_type
        if draft.content_format != "story":
            media_params["caption"] = draft.text
        container, _ = request_json(
            "POST",
            f"{self.graph_url}/{account.external_account_id}/media",
            provider="Instagram",
            headers=headers,
            data=media_params,
        )
        container_id = container.get("id")
        if not container_id:
            raise IntegrationError("Instagram did not return a media container ID.")
        if content_type.startswith("video/"):
            self._wait_for_video_container(headers, container_id)
        published, _ = request_json(
            "POST",
            f"{self.graph_url}/{account.external_account_id}/media_publish",
            provider="Instagram",
            headers=headers,
            data={"creation_id": container_id},
        )
        return self.post_id(published)

    def _wait_for_video_container(self, headers, container_id):
        for attempt in range(5):
            payload, _ = request_json(
                "GET",
                f"{self.graph_url}/{container_id}",
                provider="Instagram",
                headers=headers,
                params={"fields": "status_code"},
            )
            status_code = payload.get("status_code")
            if status_code == "FINISHED":
                return
            if status_code in {"ERROR", "EXPIRED"}:
                raise IntegrationError(
                    f"Instagram media processing finished with status {status_code}.",
                    code="media_processing_failed",
                )
            if attempt < 4:
                time.sleep(60)
        raise IntegrationError(
            "Instagram video is still processing. Retry publication after the media is ready.",
            status_code=503,
            code="media_processing_pending",
        )

    def list_comments(self, account, post_id):
        return self.list_comments_page(account, post_id)["results"]

    def list_comments_page(self, account, post_id, cursor=None):
        params = {"fields": "id,text,username,timestamp", "limit": 100}
        if cursor:
            params["after"] = cursor
        payload, _ = request_json(
            "GET",
            f"{self.graph_url}/{post_id}/comments",
            provider="Instagram",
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
                "text": comment.get("text") or "",
                "author": comment.get("username") or "",
                "created_at": comment.get("timestamp"),
            }
            for comment in comments
            if isinstance(comment, dict) and comment.get("id")
            ],
            "next_cursor": cursors.get("after") if paging.get("next") else None,
        }

    def list_posts_page(self, account, cursor=None):
        params = {
            "fields": "id,caption,media_type,timestamp,permalink",
            "limit": 100,
        }
        if cursor:
            params["after"] = cursor
        payload, _ = request_json(
            "GET",
            f"{self.graph_url}/{account.external_account_id}/media",
            provider="Instagram",
            headers=self.token_headers(account),
            params=params,
        )
        posts = payload.get("data")
        if not isinstance(posts, list):
            raise IntegrationError("Meta returned an invalid Instagram media list.")
        paging = payload.get("paging") or {}
        cursors = paging.get("cursors") or {}
        return {
            "results": [
                {
                    "id": str(post["id"]),
                    "text": post.get("caption") or "",
                    "media_type": str(post.get("media_type") or "post")[:50],
                    "permalink": post.get("permalink") or "",
                    "created_at": post.get("timestamp"),
                }
                for post in posts
                if isinstance(post, dict) and post.get("id")
            ],
            "next_cursor": cursors.get("after") if paging.get("next") else None,
        }

    def reply_to_comment(self, account, post_id, comment_id, message):
        payload, _ = request_json(
            "POST",
            f"{self.graph_url}/{comment_id}/replies",
            provider="Instagram",
            headers=self.token_headers(account),
            data={"message": message},
        )
        return self.comment_reply_id(payload)

    def sync_metrics(self, account):
        payload, _ = request_json(
            "GET",
            f"{self.graph_url}/{account.external_account_id}",
            provider="Instagram",
            headers=self.token_headers(account),
            params={"fields": "id,username,followers_count,media_count"},
        )
        return {
            key: value
            for key, value in payload.items()
            if key in {"followers_count", "media_count"} and isinstance(value, (int, float))
        }

    def sync_view_analytics(self, account, *, start_date, end_date, post_ids):
        if "instagram_manage_insights" not in account.scopes:
            return {
                "status": "requires_reconnect",
                "detail": "Reconnect this Instagram account and grant instagram_manage_insights.",
                "history": [],
                "post_views": [],
            }

        period_totals = {}
        status = "available"
        detail = ""
        for days in (1, 7, 30, 365):
            period_start = end_date - timedelta(days=days - 1)
            since = datetime.combine(period_start, datetime_time.min, tzinfo=timezone.utc)
            until = datetime.combine(
                end_date + timedelta(days=1),
                datetime_time.min,
                tzinfo=timezone.utc,
            ) - timedelta(seconds=1)
            try:
                payload, _ = request_json(
                    "GET",
                    f"{self.graph_url}/{account.external_account_id}/insights",
                    provider="Instagram",
                    headers=self.token_headers(account),
                    params={
                        "metric": "views",
                        "metric_type": "total_value",
                        "period": "day",
                        "since": int(since.timestamp()),
                        "until": int(until.timestamp()),
                    },
                )
            except IntegrationError as exc:
                status = "partial" if period_totals else "unavailable"
                detail = str(exc)
                break
            metrics = payload.get("data")
            if not isinstance(metrics, list):
                raise IntegrationError("Meta returned an invalid Instagram Insights response.")
            for metric in metrics:
                if not isinstance(metric, dict) or metric.get("name") != "views":
                    continue
                total = metric.get("total_value")
                value = total.get("value") if isinstance(total, dict) else None
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    period_totals[str(days)] = int(value)

        post_views = []
        post_errors = 0
        recent_ids = list(post_ids[:25])
        for post_id in recent_ids:
            try:
                insight, _ = request_json(
                    "GET",
                    f"{self.graph_url}/{post_id}/insights",
                    provider="Instagram",
                    headers=self.token_headers(account),
                    params={"metric": "total_views", "period": "total_over_range"},
                )
            except IntegrationError:
                post_errors += 1
                continue
            data = insight.get("data")
            if not isinstance(data, list):
                post_errors += 1
                continue
            found = False
            for metric in data:
                if not isinstance(metric, dict) or metric.get("name") != "total_views":
                    continue
                rows = metric.get("values")
                if not isinstance(rows, list):
                    continue
                for row in rows:
                    value = row.get("value") if isinstance(row, dict) else None
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        post_views.append({"post_id": post_id, "views": int(value)})
                        found = True
            if not found:
                post_errors += 1

        return {
            "status": status,
            "detail": detail,
            "history": [],
            "history_detail": "Instagram provides views as period totals, not a daily time series.",
            "period_totals": period_totals,
            "source": "Instagram Insights: views",
            "post_views": post_views,
            "post_source": "Instagram Media Insights: total_views",
            "post_status": "partial" if post_errors else "available",
            "freshness_lag_days": 2,
            "post_detail": (
                f"Metrics were unavailable for {post_errors} of {len(recent_ids)} recent posts."
                if post_errors
                else f"Lifetime views for up to {len(recent_ids)} recent discovered posts."
            ),
        }

    def subscribe_webhook(self, account):
        payload, _ = request_json(
            "POST",
            f"{self.graph_url}/{account.external_account_id}/subscribed_apps",
            provider="Instagram",
            headers=self.token_headers(account),
            data={"subscribed_fields": "comments"},
        )
        return self.confirm_webhook_subscription(payload)
