import os

import httpx

from core.integrations.base import (
    IntegrationError,
    OAuthProvider,
    ProviderAccount,
    parse_token_payload,
    request_json,
)


class XProvider(OAuthProvider):
    platform = "x"
    display_name = "X"
    authorize_endpoint = "https://x.com/i/oauth2/authorize"
    token_endpoint = "https://api.x.com/2/oauth2/token"
    client_id_env = "X_CLIENT_ID"
    redirect_uri_env = "X_REDIRECT_URI"
    scopes = ("tweet.read", "tweet.write", "users.read", "offline.access")
    uses_pkce = True

    def publishing_capabilities(self):
        return [
            {
                "format": "feed",
                "label": "Feed post",
                "media_types": [],
                "media_required": False,
                "max_media": 0,
                "detail": "Text-only posts through the currently configured integration.",
            },
        ]

    @property
    def client_secret(self):
        return os.getenv("X_CLIENT_SECRET", "").strip()

    def exchange_code(self, code, *, code_verifier=""):
        data = {
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": self.redirect_uri,
            "code_verifier": code_verifier,
        }
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        auth = None
        if self.client_secret:
            auth = httpx.BasicAuth(self.client_id, self.client_secret)
        else:
            data["client_id"] = self.client_id
        payload, _ = request_json(
            "POST",
            self.token_endpoint,
            provider="X",
            data=data,
            headers=headers,
            auth=auth,
        )
        return parse_token_payload(payload, scopes=self.scopes)

    def refresh(self, account):
        data = {"grant_type": "refresh_token", "refresh_token": account.refresh_token}
        auth = None
        if self.client_secret:
            auth = httpx.BasicAuth(self.client_id, self.client_secret)
        else:
            data["client_id"] = self.client_id
        payload, _ = request_json(
            "POST",
            self.token_endpoint,
            provider="X",
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            auth=auth,
        )
        return parse_token_payload(payload, scopes=account.scopes)

    def account_list(self, tokens):
        payload, _ = request_json(
            "GET",
            "https://api.x.com/2/users/me",
            provider="X",
            headers={"Authorization": f"Bearer {tokens.access_token}"},
            params={"user.fields": "id,name,username"},
        )
        user = payload.get("data")
        if not isinstance(user, dict) or not user.get("id"):
            raise IntegrationError("X did not return an authenticated user.")
        return [
            ProviderAccount(
                platform="x",
                external_account_id=str(user["id"]),
                display_name=str(user.get("name") or user.get("username") or user["id"]),
                access_token=tokens.access_token,
                refresh_token=tokens.refresh_token,
                expires_in=tokens.expires_in,
                scopes=tokens.scopes,
                provider_data={"username": user.get("username", "")},
            )
        ]

    def publish(self, account, draft):
        if draft.content_format != "feed":
            raise IntegrationError(
                f"X does not support {draft.content_format} publishing through this app.",
                status_code=501,
                code="capability_unavailable",
            )
        if draft.media.exists():
            raise IntegrationError(
                "X publishing currently supports text-only posts through this integration.",
                status_code=501,
                code="capability_unavailable",
            )
        payload, _ = request_json(
            "POST",
            "https://api.x.com/2/tweets",
            provider="X",
            headers=self.token_headers(account),
            json={"text": draft.text},
        )
        post = payload.get("data")
        if not isinstance(post, dict) or not post.get("id"):
            raise IntegrationError("X did not return a post ID.")
        return str(post["id"])

    def list_posts_page(self, account, cursor=None):
        params = {
            "max_results": 100,
            "tweet.fields": "created_at,conversation_id,public_metrics",
        }
        if cursor:
            params["pagination_token"] = cursor
        payload, _ = request_json(
            "GET",
            f"https://api.x.com/2/users/{account.external_account_id}/tweets",
            provider="X",
            headers=self.token_headers(account),
            params=params,
        )
        posts = payload.get("data") or []
        if not isinstance(posts, list):
            raise IntegrationError("X returned an invalid post list.")
        return {
            "results": [
                {
                    "id": str(post["id"]),
                    "text": post.get("text", ""),
                    "title": "",
                    "media_type": "post",
                    "permalink": f"https://x.com/i/web/status/{post['id']}",
                    "created_at": post.get("created_at"),
                }
                for post in posts
                if isinstance(post, dict) and post.get("id")
            ],
            "next_cursor": (payload.get("meta") or {}).get("next_token"),
        }

    def list_comments(self, account, post_id=""):
        return self.list_comments_page(account, post_id)["results"]

    def list_comments_page(self, account, post_id="", cursor=None):
        params = {
            "max_results": 100,
            "tweet.fields": "author_id,created_at,conversation_id,in_reply_to_user_id,public_metrics",
        }
        if cursor:
            params["pagination_token"] = cursor
        payload, _ = request_json(
            "GET",
            f"https://api.x.com/2/users/{account.external_account_id}/mentions",
            provider="X",
            headers=self.token_headers(account),
            params=params,
        )
        posts = payload.get("data") or []
        if not isinstance(posts, list):
            raise IntegrationError("X returned an invalid mentions list.")
        return {
            "results": [
            {
                "id": str(post.get("id", "")),
                "text": post.get("text", ""),
                "author": post.get("author_id", ""),
                "created_at": post.get("created_at"),
                "metrics": {
                    key: value
                    for key, value in (post.get("public_metrics") or {}).items()
                    if isinstance(value, (int, float))
                },
            }
            for post in posts
            if isinstance(post, dict) and post.get("id")
            ],
            "next_cursor": (payload.get("meta") or {}).get("next_token"),
        }

    def reply_to_comment(self, account, post_id, comment_id, message):
        payload, _ = request_json(
            "POST",
            "https://api.x.com/2/tweets",
            provider="X",
            headers=self.token_headers(account),
            json={
                "text": message,
                "reply": {"in_reply_to_tweet_id": comment_id},
            },
        )
        post = payload.get("data")
        if not isinstance(post, dict) or not post.get("id"):
            raise IntegrationError("X did not return a reply ID.")
        return str(post["id"])

    def sync_metrics(self, account):
        payload, _ = request_json(
            "GET",
            f"https://api.x.com/2/users/{account.external_account_id}",
            provider="X",
            headers=self.token_headers(account),
            params={"user.fields": "public_metrics"},
        )
        user = payload.get("data")
        metrics = user.get("public_metrics") if isinstance(user, dict) else None
        if not isinstance(metrics, dict):
            raise IntegrationError("X did not return public account metrics.")
        return {
            key: value
            for key, value in metrics.items()
            if isinstance(value, (int, float))
        }
