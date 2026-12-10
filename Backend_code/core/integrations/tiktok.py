import math
import os
from urllib.parse import urlencode, urlparse

from .base import (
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
    scopes = ("user.info.basic", "video.publish", "video.upload")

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

    def publish(self, account, draft):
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
