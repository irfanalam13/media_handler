import os
from urllib.parse import quote, urlparse

from core.integrations.base import (
    IntegrationError,
    OAuthProvider,
    ProviderAccount,
    parse_token_payload,
    request_json,
    request_response,
)


class LinkedInProvider(OAuthProvider):
    platform = "linkedin"
    display_name = "LinkedIn"
    authorize_endpoint = "https://www.linkedin.com/oauth/v2/authorization"
    token_endpoint = "https://www.linkedin.com/oauth/v2/accessToken"
    client_id_env = "LINKEDIN_CLIENT_ID"
    client_secret_env = "LINKEDIN_CLIENT_SECRET"
    redirect_uri_env = "LINKEDIN_REDIRECT_URI"

    def publishing_capabilities(self):
        return [
            {
                "format": "feed",
                "label": "Feed post",
                "media_types": [],
                "media_required": False,
                "max_media": 0,
                "detail": "Text-only member posts through the currently configured integration.",
            },
        ]

    @property
    def scopes(self):
        configured = os.getenv("LINKEDIN_SCOPES", "openid profile w_member_social")
        return tuple(scope for scope in configured.split() if scope)

    def check_configuration(self):
        super().check_configuration()
        if urlparse(self.redirect_uri).scheme != "https":
            raise IntegrationError(
                "LINKEDIN_REDIRECT_URI must use HTTPS.",
                status_code=503,
                code="provider_not_configured",
            )

    def exchange_code(self, code, *, code_verifier=""):
        payload, _ = request_json(
            "POST",
            self.token_endpoint,
            provider="LinkedIn",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "redirect_uri": self.redirect_uri,
            },
            headers={"Accept": "application/json"},
        )
        return parse_token_payload(payload, scopes=self.scopes)

    def refresh(self, account):
        payload, _ = request_json(
            "POST",
            self.token_endpoint,
            provider="LinkedIn",
            data={
                "grant_type": "refresh_token",
                "refresh_token": account.refresh_token,
                "client_id": self.client_id,
                "client_secret": self.client_secret,
            },
            headers={"Accept": "application/json"},
        )
        return parse_token_payload(payload, scopes=account.scopes)

    def account_list(self, tokens):
        payload, _ = request_json(
            "GET",
            "https://api.linkedin.com/v2/userinfo",
            provider="LinkedIn",
            headers={"Authorization": f"Bearer {tokens.access_token}"},
        )
        member_id = payload.get("sub")
        if not isinstance(member_id, str) or not member_id:
            raise IntegrationError("LinkedIn did not return a member identifier.")
        name = " ".join(
            part for part in (payload.get("given_name"), payload.get("family_name")) if part
        ) or payload.get("name") or member_id
        return [
            ProviderAccount(
                platform="linkedin",
                external_account_id=member_id,
                display_name=str(name),
                access_token=tokens.access_token,
                refresh_token=tokens.refresh_token,
                expires_in=tokens.expires_in,
                scopes=tokens.scopes,
                provider_data={"person_urn": f"urn:li:person:{member_id}"},
            )
        ]

    def publish(self, account, draft):
        if draft.content_format != "feed":
            raise IntegrationError(
                f"LinkedIn does not support {draft.content_format} publishing through this app.",
                status_code=501,
                code="capability_unavailable",
            )
        if draft.media.exists():
            raise IntegrationError(
                "LinkedIn currently supports text-only posts through this integration.",
                status_code=501,
                code="capability_unavailable",
            )
        person_urn = account.provider_data.get("person_urn") or (
            f"urn:li:person:{account.external_account_id}"
        )
        response = request_response(
            "POST",
            "https://api.linkedin.com/rest/posts",
            provider="LinkedIn",
            headers={
                **self.token_headers(account),
                "Linkedin-Version": os.getenv("LINKEDIN_API_VERSION", "202611"),
                "X-Restli-Protocol-Version": "2.0.0",
                "Content-Type": "application/json",
            },
            json={
                "author": person_urn,
                "commentary": draft.text,
                "visibility": "PUBLIC",
                "distribution": {
                    "feedDistribution": "MAIN_FEED",
                    "targetEntities": [],
                    "thirdPartyDistributionChannels": [],
                },
                "lifecycleState": "PUBLISHED",
                "isReshareDisabledByAuthor": False,
            },
        )
        post_id = response.headers.get("x-restli-id")
        if not post_id:
            raise IntegrationError("LinkedIn did not return a published post ID.")
        return post_id

    @staticmethod
    def _require_comment_read_scope(account):
        scopes = getattr(account, "scopes", None)
        if scopes and "r_member_social" not in scopes:
            raise IntegrationError(
                "LinkedIn post and comment discovery requires Community Management API access "
                "and the r_member_social scope. Configure LINKEDIN_SCOPES and reconnect.",
                status_code=403,
                code="missing_scope",
            )

    def list_posts_page(self, account, cursor=None):
        self._require_comment_read_scope(account)
        try:
            start = max(0, int(cursor or 0))
        except (TypeError, ValueError) as exc:
            raise IntegrationError("LinkedIn returned an invalid post cursor.") from exc
        author = account.provider_data.get("person_urn") or (
            f"urn:li:person:{account.external_account_id}"
        )
        payload, _ = request_json(
            "GET",
            "https://api.linkedin.com/rest/posts",
            provider="LinkedIn",
            headers={
                **self.token_headers(account),
                "Linkedin-Version": os.getenv("LINKEDIN_API_VERSION", "202611"),
                "X-Restli-Protocol-Version": "2.0.0",
            },
            params={"q": "author", "author": author, "start": start, "count": 100},
        )
        elements = payload.get("elements")
        if not isinstance(elements, list):
            raise IntegrationError("LinkedIn returned an invalid post list.")
        paging = payload.get("paging") or {}
        count = paging.get("count", len(elements))
        total = paging.get("total")
        next_cursor = (
            str(start + count)
            if count and (total is None and len(elements) >= count or total is not None and start + count < total)
            else None
        )
        results = []
        for post in elements:
            if not isinstance(post, dict) or not post.get("id"):
                continue
            commentary = post.get("commentary") or ""
            if isinstance(commentary, dict):
                commentary = commentary.get("text") or ""
            post_id = str(post["id"])
            results.append({
                "id": post_id,
                "text": str(commentary),
                "title": "",
                "media_type": "post",
                "permalink": f"https://www.linkedin.com/feed/update/{post_id}/",
                "created_at": post.get("createdAt"),
            })
        return {"results": results, "next_cursor": next_cursor}

    def list_comments(self, account, post_id):
        return self.list_comments_page(account, post_id)["results"]

    def list_comments_page(self, account, post_id, cursor=None):
        self._require_comment_read_scope(account)
        try:
            start = max(0, int(cursor or 0))
        except (TypeError, ValueError) as exc:
            raise IntegrationError("LinkedIn returned an invalid comment cursor.") from exc
        payload, _ = request_json(
            "GET",
            f"https://api.linkedin.com/rest/socialActions/{quote(post_id, safe='')}/comments",
            provider="LinkedIn",
            headers={
                **self.token_headers(account),
                "Linkedin-Version": os.getenv("LINKEDIN_API_VERSION", "202611"),
                "X-Restli-Protocol-Version": "2.0.0",
            },
            params={"start": start, "count": 100},
        )
        elements = payload.get("elements")
        if not isinstance(elements, list):
            raise IntegrationError("LinkedIn returned an invalid comment list.")
        paging = payload.get("paging") or {}
        count = paging.get("count", len(elements))
        total = paging.get("total")
        next_cursor = (
            str(start + count)
            if count and (total is None and len(elements) >= count or total is not None and start + count < total)
            else None
        )
        return {
            "results": [
            {
                "id": str(comment.get("commentUrn") or comment.get("id", "")),
                "text": (comment.get("message") or {}).get("text", ""),
                "author": comment.get("actor", ""),
                "created_at": comment.get("created", {}).get("time"),
            }
            for comment in elements
            if isinstance(comment, dict) and comment.get("id") is not None
            ],
            "next_cursor": next_cursor,
        }

    def reply_to_comment(self, account, post_id, comment_id, message):
        response = request_response(
            "POST",
            f"https://api.linkedin.com/rest/socialActions/{quote(post_id, safe='')}/comments",
            provider="LinkedIn",
            headers={
                **self.token_headers(account),
                "Linkedin-Version": os.getenv("LINKEDIN_API_VERSION", "202611"),
                "X-Restli-Protocol-Version": "2.0.0",
                "Content-Type": "application/json",
            },
            json={
                "actor": account.provider_data.get("person_urn")
                or f"urn:li:person:{account.external_account_id}",
                "object": post_id,
                "message": {"text": message},
                "parentComment": comment_id,
            },
        )
        reply_id = response.headers.get("x-restli-id")
        if not reply_id:
            raise IntegrationError("LinkedIn did not return a reply ID.")
        return reply_id
