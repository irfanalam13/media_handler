from django.conf import settings

from core.integrations.base import (
    IntegrationError,
    OAuthProvider,
    parse_token_payload,
    request_json,
)


class MetaProvider(OAuthProvider):
    client_id_env = "META_APP_ID"
    client_secret_env = "META_APP_SECRET"

    @property
    def graph_url(self):
        return f"https://graph.facebook.com/{settings.META_GRAPH_VERSION}"

    @property
    def authorize_endpoint(self):
        return f"https://www.facebook.com/{settings.META_GRAPH_VERSION}/dialog/oauth"

    @property
    def token_endpoint(self):
        return f"{self.graph_url}/oauth/access_token"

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

    def page_accounts(self, tokens):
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
        return [
            page
            for page in pages
            if isinstance(page, dict) and page.get("id") and page.get("access_token")
        ]

    @staticmethod
    def post_id(payload):
        post_id = payload.get("post_id") or payload.get("id")
        if not isinstance(post_id, str) or not post_id:
            raise IntegrationError("Meta did not return a published post ID.")
        return post_id

    @staticmethod
    def comment_reply_id(payload):
        reply_id = payload.get("id")
        if not isinstance(reply_id, str) or not reply_id:
            raise IntegrationError("Meta did not return a reply ID.")
        return reply_id

    @staticmethod
    def confirm_webhook_subscription(payload):
        if payload.get("success") is not True:
            raise IntegrationError("Meta did not confirm the webhook subscription.")
        return True
