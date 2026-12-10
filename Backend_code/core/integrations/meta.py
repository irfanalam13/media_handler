import os

from django.conf import settings

from core.cloudinary_media import CloudinaryMediaError, signed_cloudinary_delivery_url

from .base import (
    IntegrationError,
    OAuthProvider,
    ProviderAccount,
    parse_token_payload,
    request_json,
)


class MetaProvider(OAuthProvider):
    authorize_endpoint = "https://www.facebook.com/{version}/dialog/oauth"
    token_endpoint = "https://graph.facebook.com/{version}/oauth/access_token"
    client_id_env = "META_APP_ID"
    client_secret_env = "META_APP_SECRET"
    redirect_uri_env = ""
    facebook_scopes = (
        "pages_show_list",
        "pages_read_engagement",
        "pages_manage_metadata",
        "pages_manage_posts",
        "pages_manage_engagement",
    )
    instagram_scopes = (
        "pages_show_list",
        "pages_read_engagement",
        "pages_manage_metadata",
        "instagram_basic",
        "instagram_content_publish",
        "instagram_manage_comments",
    )

    @property
    def scopes(self):
        return (
            self.instagram_scopes
            if self.platform == "instagram"
            else self.facebook_scopes
        )

    @property
    def graph_url(self):
        return f"https://graph.facebook.com/{settings.META_GRAPH_VERSION}"

    @property
    def authorize_endpoint(self):
        return f"https://www.facebook.com/{settings.META_GRAPH_VERSION}/dialog/oauth"

    @property
    def token_endpoint(self):
        return f"{self.graph_url}/oauth/access_token"

    @property
    def redirect_uri(self):
        return self._required_env(self.redirect_uri_env)

    def scope_parameter(self):
        return ",".join(self.scopes)

    def exchange_code(self, code, *, code_verifier=""):
        payload, _ = request_json(
            "GET",
            self.token_endpoint,
            provider="Meta",
            params={
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "redirect_uri": self.redirect_uri,
                "code": code,
            },
        )
        short_lived = parse_token_payload(payload, scopes=self.scopes)
        payload, _ = request_json(
            "GET",
            self.token_endpoint,
            provider="Meta",
            params={
                "grant_type": "fb_exchange_token",
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "fb_exchange_token": short_lived.access_token,
            },
        )
        return parse_token_payload(payload, scopes=short_lived.scopes)

    def account_list(self, tokens):
        payload, _ = request_json(
            "GET",
            f"{self.graph_url}/me/accounts",
            provider="Meta",
            headers={"Authorization": f"Bearer {tokens.access_token}"},
            params={
                "fields": "id,name,access_token,instagram_business_account{id,username}",
                "limit": 100,
            },
        )
        pages = payload.get("data")
        if not isinstance(pages, list):
            raise IntegrationError("Meta returned an invalid Page list.")

        accounts = []
        for page in pages:
            if not isinstance(page, dict) or not page.get("id") or not page.get("access_token"):
                continue
            page_token = page["access_token"]
            page_name = str(page.get("name") or page["id"])
            page_data = {"page_id": page["id"]}
            if self.platform == "facebook":
                accounts.append(
                    ProviderAccount(
                        platform="facebook",
                        external_account_id=str(page["id"]),
                        display_name=page_name,
                        access_token=page_token,
                        scopes=tokens.scopes,
                        provider_data=page_data,
                    )
                )
                continue
            instagram = page.get("instagram_business_account")
            if isinstance(instagram, dict) and instagram.get("id"):
                accounts.append(
                    ProviderAccount(
                        platform="instagram",
                        external_account_id=str(instagram["id"]),
                        display_name=str(instagram.get("username") or page_name),
                        access_token=page_token,
                        scopes=tokens.scopes,
                        provider_data={
                            **page_data,
                            "instagram_account_id": str(instagram["id"]),
                        },
                    )
                )
        return accounts

    def publish(self, account, draft):
        if self.platform == "facebook":
            if draft.media.exists():
                raise IntegrationError(
                    "Facebook publishing currently supports text-only Page posts.",
                    status_code=501,
                    code="capability_unavailable",
                )
            payload, _ = request_json(
                "POST",
                f"{self.graph_url}/{account.external_account_id}/feed",
                provider="Facebook",
                headers=self.token_headers(account),
                data={"message": draft.text},
            )
            return self._post_id(payload)

        media = list(draft.media.all())
        if len(media) != 1 or media[0].content_type.lower() not in {
            "image/jpeg",
            "image/jpg",
        }:
            raise IntegrationError(
                "Instagram publishing requires exactly one JPEG image.",
                status_code=400,
                code="unsupported_media",
            )
        public_base = os.getenv("PUBLIC_MEDIA_BASE_URL", "").strip()
        if not media[0].cloudinary_public_id:
            raise IntegrationError(
                "This image is stored locally. Re-upload it after configuring Cloudinary before Instagram publishing.",
                status_code=400,
                code="unsupported_media",
            )
        try:
            image_url = signed_cloudinary_delivery_url(media[0], public_base)
        except CloudinaryMediaError as exc:
            raise IntegrationError(
                str(exc),
                status_code=503,
                code="provider_not_configured",
            ) from exc
        headers = self.token_headers(account)
        container, _ = request_json(
            "POST",
            f"{self.graph_url}/{account.external_account_id}/media",
            provider="Instagram",
            headers=headers,
            data={"image_url": image_url, "caption": draft.text},
        )
        container_id = container.get("id")
        if not container_id:
            raise IntegrationError("Instagram did not return a media container ID.")
        published, _ = request_json(
            "POST",
            f"{self.graph_url}/{account.external_account_id}/media_publish",
            provider="Instagram",
            headers=headers,
            data={"creation_id": container_id},
        )
        return self._post_id(published)

    def list_comments(self, account, post_id):
        fields = (
            "id,text,username,timestamp"
            if self.platform == "instagram"
            else "id,message,from,created_time"
        )
        payload, _ = request_json(
            "GET",
            f"{self.graph_url}/{post_id}/comments",
            provider="Instagram" if self.platform == "instagram" else "Facebook",
            headers=self.token_headers(account),
            params={"fields": fields, "limit": 100},
        )
        comments = payload.get("data")
        if not isinstance(comments, list):
            raise IntegrationError("Meta returned an invalid comment list.")
        return [
            {
                "id": str(comment.get("id", "")),
                "text": comment.get("text") or comment.get("message") or "",
                "author": (
                    comment.get("username")
                    or (comment.get("from") or {}).get("name")
                    or ""
                ),
                "created_at": comment.get("timestamp") or comment.get("created_time"),
            }
            for comment in comments
            if isinstance(comment, dict) and comment.get("id")
        ]

    def reply_to_comment(self, account, post_id, comment_id, message):
        endpoint = (
            f"{self.graph_url}/{comment_id}/replies"
            if self.platform == "instagram"
            else f"{self.graph_url}/{comment_id}/comments"
        )
        payload, _ = request_json(
            "POST",
            endpoint,
            provider="Instagram" if self.platform == "instagram" else "Facebook",
            headers=self.token_headers(account),
            data={"message": message},
        )
        reply_id = payload.get("id")
        if not isinstance(reply_id, str) or not reply_id:
            raise IntegrationError("Meta did not return a reply ID.")
        return reply_id

    def sync_metrics(self, account):
        fields = (
            "id,username,followers_count,media_count"
            if self.platform == "instagram"
            else "id,name,fan_count,followers_count"
        )
        payload, _ = request_json(
            "GET",
            f"{self.graph_url}/{account.external_account_id}",
            provider="Instagram" if self.platform == "instagram" else "Facebook",
            headers=self.token_headers(account),
            params={"fields": fields},
        )
        return {
            key: value
            for key, value in payload.items()
            if key in {"followers_count", "media_count", "fan_count"}
            and isinstance(value, (int, float))
        }

    def subscribe_webhook(self, account):
        field = "feed" if self.platform == "facebook" else "comments"
        payload, _ = request_json(
            "POST",
            f"{self.graph_url}/{account.external_account_id}/subscribed_apps",
            provider="Facebook" if self.platform == "facebook" else "Instagram",
            headers=self.token_headers(account),
            data={"subscribed_fields": field},
        )
        if payload.get("success") is not True:
            raise IntegrationError("Meta did not confirm the webhook subscription.")
        return True

    @staticmethod
    def _post_id(payload):
        post_id = payload.get("id")
        if not isinstance(post_id, str) or not post_id:
            raise IntegrationError("Meta did not return a published post ID.")
        return post_id


class FacebookProvider(MetaProvider):
    platform = "facebook"
    display_name = "Facebook Pages"
    redirect_uri_env = "META_FACEBOOK_REDIRECT_URI"


class InstagramProvider(MetaProvider):
    platform = "instagram"
    display_name = "Instagram"
    redirect_uri_env = "META_INSTAGRAM_REDIRECT_URI"
