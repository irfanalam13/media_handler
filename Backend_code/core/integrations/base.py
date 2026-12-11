from dataclasses import dataclass
import base64
import hashlib
import os
import time
from datetime import timedelta
from urllib.parse import urlencode

import httpx
from django.core.exceptions import ImproperlyConfigured

from core.fields import get_token_cipher


class IntegrationError(Exception):
    def __init__(self, message, *, status_code=502, code="provider_error"):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


@dataclass(frozen=True)
class OAuthTokens:
    access_token: str
    refresh_token: str = ""
    expires_in: int | None = None
    scopes: tuple[str, ...] = ()
    extra: dict | None = None


@dataclass(frozen=True)
class ProviderAccount:
    platform: str
    external_account_id: str
    display_name: str
    access_token: str
    refresh_token: str = ""
    expires_in: int | None = None
    scopes: tuple[str, ...] = ()
    provider_data: dict | None = None


def request_json(method, url, *, provider, timeout=20, **kwargs):
    response = request_response(method, url, provider=provider, timeout=timeout, **kwargs)
    try:
        payload = response.json()
    except ValueError as exc:
        raise IntegrationError(
            f"{provider} returned an invalid response.",
            code="provider_invalid_response",
        ) from exc
    if not isinstance(payload, dict):
        raise IntegrationError(
            f"{provider} returned an invalid response.",
            code="provider_invalid_response",
        )
    return payload, response


def request_response(method, url, *, provider, timeout=20, **kwargs):
    try:
        response = httpx.request(method, url, timeout=timeout, **kwargs)
    except httpx.TimeoutException as exc:
        raise IntegrationError(
            f"{provider} did not respond before the request timed out.",
            code="provider_timeout",
        ) from exc
    except httpx.RequestError as exc:
        raise IntegrationError(
            f"Could not reach {provider}.",
            code="provider_unreachable",
        ) from exc

    if not response.is_success:
        raise IntegrationError(
            f"{provider} rejected the request (HTTP {response.status_code}).",
            code="provider_rejected_request",
        )
    return response


class OAuthProvider:
    platform = ""
    display_name = ""
    authorize_endpoint = ""
    token_endpoint = ""
    client_id_env = ""
    client_secret_env = ""
    redirect_uri_env = ""
    scopes: tuple[str, ...] = ()
    uses_pkce = False

    @property
    def client_id(self):
        return self._required_env(self.client_id_env)

    @property
    def client_secret(self):
        if not self.client_secret_env:
            return ""
        return self._required_env(self.client_secret_env)

    @property
    def redirect_uri(self):
        return self._required_env(self.redirect_uri_env)

    @staticmethod
    def _required_env(name):
        value = os.getenv(name, "").strip()
        if not value:
            raise IntegrationError(
                f"{name} must be configured to connect this provider.",
                status_code=503,
                code="provider_not_configured",
            )
        return value

    def check_configuration(self):
        self.client_id
        self.client_secret
        self.redirect_uri
        get_token_cipher()
        return True

    def status(self):
        try:
            self.check_configuration()
        except (IntegrationError, ImproperlyConfigured) as exc:
            return {
                "platform": self.platform,
                "name": self.display_name,
                "available": False,
                "detail": str(exc),
            }
        return {
            "platform": self.platform,
            "name": self.display_name,
            "available": True,
            "detail": "Ready to authorize.",
        }

    def authorization_url(self, *, state, code_verifier=""):
        self.check_configuration()
        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "state": state,
            "scope": self.scope_parameter(),
        }
        params.update(self.extra_authorization_params())
        if self.uses_pkce:
            if not code_verifier:
                raise IntegrationError("A PKCE verifier is required.", status_code=400)
            challenge = base64.urlsafe_b64encode(
                hashlib.sha256(code_verifier.encode("ascii")).digest()
            ).rstrip(b"=").decode("ascii")
            params["code_challenge"] = challenge
            params["code_challenge_method"] = "S256"
        return f"{self.authorize_endpoint}?{urlencode(params)}"

    def scope_parameter(self):
        return " ".join(self.scopes)

    def extra_authorization_params(self):
        return {}

    def exchange_code(self, code, *, code_verifier=""):
        raise NotImplementedError

    def account_list(self, tokens):
        raise NotImplementedError

    def refresh(self, account):
        raise IntegrationError(
            f"{self.display_name} did not provide a refresh token. Reconnect the account.",
            status_code=401,
            code="reauthorization_required",
        )

    def access_token_for(self, account):
        if not account.access_token:
            raise IntegrationError(
                "This account has no stored authorization. Reconnect it.",
                status_code=401,
                code="reauthorization_required",
            )
        if (
            account.token_expires_at is None
            or account.token_expires_at.timestamp() > time.time() + 60
        ):
            return account.access_token
        if not account.refresh_token:
            raise IntegrationError(
                f"{self.display_name} authorization has expired. Reconnect the account.",
                status_code=401,
                code="reauthorization_required",
            )
        refreshed = self.refresh(account)
        account.access_token = refreshed.access_token
        if refreshed.refresh_token:
            account.refresh_token = refreshed.refresh_token
        if refreshed.expires_in:
            from django.utils import timezone

            account.token_expires_at = timezone.now() + timedelta(seconds=refreshed.expires_in)
        account.save(update_fields=["access_token", "refresh_token", "token_expires_at"])
        return account.access_token

    def publish(self, account, draft):
        raise IntegrationError(
            f"Publishing is not implemented for {self.display_name}.",
            status_code=501,
            code="capability_unavailable",
        )

    def publishing_capabilities(self):
        return [
            {
                "format": "feed",
                "label": "Feed post",
                "media_types": [],
                "media_required": False,
                "max_media": 0,
                "detail": "Text-only feed publishing.",
            }
        ]

    def list_comments(self, account, post_id):
        raise IntegrationError(
            f"Comment retrieval is not available for {self.display_name}.",
            status_code=501,
            code="capability_unavailable",
        )

    def list_posts_page(self, account, cursor=None):
        raise IntegrationError(
            f"Post discovery is not available for {self.display_name}.",
            status_code=501,
            code="capability_unavailable",
        )

    def list_comments_page(self, account, post_id, cursor=None):
        return {
            "results": self.list_comments(account, post_id),
            "next_cursor": None,
        }

    def reply_to_comment(self, account, post_id, comment_id, message):
        raise IntegrationError(
            f"Comment replies are not available for {self.display_name}.",
            status_code=501,
            code="capability_unavailable",
        )

    def sync_metrics(self, account):
        raise IntegrationError(
            f"Metrics are not available for {self.display_name}.",
            status_code=501,
            code="capability_unavailable",
        )

    def subscribe_webhook(self, account):
        raise IntegrationError(
            f"Webhooks are not available for {self.display_name}.",
            status_code=501,
            code="capability_unavailable",
        )

    def token_headers(self, account):
        return {"Authorization": f"Bearer {self.access_token_for(account)}"}


def parse_token_payload(payload, *, scopes=()):
    if not isinstance(payload, dict):
        raise IntegrationError(
            "The provider returned an invalid token response.",
            code="invalid_token_response",
        )
    access_token = payload.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise IntegrationError(
            "The provider did not return an access token.",
            code="invalid_token_response",
        )
    expires_in = payload.get("expires_in")
    try:
        expires_in = int(expires_in) if expires_in is not None else None
    except (TypeError, ValueError):
        expires_in = None
    returned_scopes = payload.get("scope")
    if isinstance(returned_scopes, str):
        scopes = tuple(returned_scopes.replace(",", " ").split())
    refresh_token = payload.get("refresh_token")
    if not isinstance(refresh_token, str):
        refresh_token = ""
    return OAuthTokens(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
        scopes=tuple(scopes),
        extra=payload,
    )


def token_expiration(expires_in):
    if not expires_in:
        return None
    from datetime import timedelta
    from django.utils import timezone

    return timezone.now() + timedelta(seconds=expires_in)
