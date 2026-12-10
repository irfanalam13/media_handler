import hashlib
import os
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlparse

from cryptography.fernet import Fernet
from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from core.integrations.base import IntegrationError, OAuthProvider, OAuthTokens, ProviderAccount
from core.integrations.meta import FacebookProvider, InstagramProvider
from core.integrations.views import _consume_state
from core.integrations.x import XProvider
from core.models import ConnectedAccount, Draft, Media, OAuthState


class OAuthIntegrationTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="social-owner",
            email="social-owner@example.com",
            password="Strong-Local-Password-1!",
        )
        self.encryption_key = Fernet.generate_key().decode("ascii")

    def test_meta_oauth_requests_only_platform_specific_permissions(self):
        facebook_scopes = set(FacebookProvider().scopes)
        instagram_scopes = set(InstagramProvider().scopes)

        self.assertIn("pages_manage_posts", facebook_scopes)
        self.assertNotIn("instagram_basic", facebook_scopes)
        self.assertIn("instagram_content_publish", instagram_scopes)
        self.assertNotIn("pages_manage_posts", instagram_scopes)

    def test_instagram_publish_uses_a_signed_media_url(self):
        account = ConnectedAccount.objects.create(
            owner=self.owner,
            platform="instagram",
            external_account_id="instagram-123",
            display_name="Owner Instagram",
            configured=True,
        )
        media = Media.objects.create(
            owner=self.owner,
            original_filename="image.jpg",
            content_type="image/jpeg",
            cloudinary_public_id="social_media_handler/random-id",
            cloudinary_resource_type="image",
            cloudinary_format="jpg",
        )
        draft = Draft.objects.create(owner=self.owner, account=account, text="Caption")
        draft.media.add(media)
        provider = InstagramProvider()

        with (
            patch.dict(
                os.environ,
                {"PUBLIC_MEDIA_BASE_URL": "https://res.cloudinary.com/test-cloud"},
            ),
            patch.object(provider, "token_headers", return_value={"Authorization": "Bearer token"}),
            patch(
                "core.integrations.meta.signed_cloudinary_delivery_url",
                return_value="https://res.cloudinary.com/test-cloud/image/authenticated/s--signature--/v1/social_media_handler/random-id.jpg",
            ) as signed_url,
            patch(
                "core.integrations.meta.request_json",
                side_effect=[({"id": "container-123"}, None), ({"id": "post-123"}, None)],
            ) as request,
        ):
            provider.publish(account, draft)

        image_url = request.call_args_list[0].kwargs["data"]["image_url"]
        self.assertEqual(
            image_url,
            "https://res.cloudinary.com/test-cloud/image/authenticated/s--signature--/v1/social_media_handler/random-id.jpg",
        )
        signed_url.assert_called_once_with(
            media,
            "https://res.cloudinary.com/test-cloud",
        )

    def test_oauth_start_uses_pkce_and_stores_only_state_hash(self):
        with override_settings(SOCIAL_TOKEN_ENCRYPTION_KEY=self.encryption_key):
            client = APIClient()
            client.force_login(self.owner)
            environment = {
                "X_CLIENT_ID": "test-client",
                "X_CLIENT_SECRET": "",
                "X_REDIRECT_URI": "http://localhost:8081/api/integrations/x/callback/",
            }
            with patch.dict(os.environ, environment, clear=False):
                response = client.get("/api/integrations/x/connect/")

            self.assertEqual(response.status_code, 302)
            query = parse_qs(urlparse(response["Location"]).query)
            state_value = query["state"][0]
            self.assertEqual(query["code_challenge_method"], ["S256"])
            self.assertIn("code_challenge", query)
            saved_state = OAuthState.objects.get(platform="x")
            self.assertEqual(
                saved_state.state_hash,
                hashlib.sha256(state_value.encode("utf-8")).hexdigest(),
            )
            self.assertNotEqual(saved_state.state_hash, state_value)
            self.assertTrue(saved_state.code_verifier)

    def test_oauth_callback_persists_provider_tokens_encrypted(self):
        with override_settings(SOCIAL_TOKEN_ENCRYPTION_KEY=self.encryption_key):
            state_value = "single-use-state"
            OAuthState.objects.create(
                owner=self.owner,
                platform="x",
                state_hash=hashlib.sha256(state_value.encode("utf-8")).hexdigest(),
            )
            provider = type(
                "FakeProvider",
                (),
                {
                    "exchange_code": lambda self, code, code_verifier="": OAuthTokens(
                        access_token="access-secret",
                        refresh_token="refresh-secret",
                        expires_in=3600,
                        scopes=("tweet.read",),
                    ),
                    "account_list": lambda self, tokens: [
                        ProviderAccount(
                            platform="x",
                            external_account_id="123",
                            display_name="Owner",
                            access_token=tokens.access_token,
                            refresh_token=tokens.refresh_token,
                            expires_in=tokens.expires_in,
                            scopes=tokens.scopes,
                        )
                    ],
                },
            )()
            with patch("core.integrations.views.get_provider", return_value=provider):
                response = APIClient().get(
                    "/api/integrations/x/callback/",
                    {"state": state_value, "code": "authorization-code"},
                )

            self.assertEqual(response.status_code, 302)
            self.assertIn("integration=connected", response["Location"])
            self.assertFalse(OAuthState.objects.exists())
            account = ConnectedAccount.objects.get(owner=self.owner, platform="x")
            self.assertEqual(account.access_token, "access-secret")
            self.assertEqual(account.refresh_token, "refresh-secret")
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT access_token, refresh_token FROM core_connectedaccount WHERE id = %s",
                    [account.pk],
                )
                stored_access, stored_refresh = cursor.fetchone()
            self.assertNotIn("access-secret", stored_access)
            self.assertNotIn("refresh-secret", stored_refresh)

    def test_oauth_callback_keeps_meta_account_when_webhook_subscription_fails(self):
        with override_settings(SOCIAL_TOKEN_ENCRYPTION_KEY=self.encryption_key):
            state_value = "meta-one-time-state"
            OAuthState.objects.create(
                owner=self.owner,
                platform="facebook",
                state_hash=hashlib.sha256(state_value.encode("utf-8")).hexdigest(),
            )
            provider = SimpleNamespace(
                exchange_code=Mock(return_value=OAuthTokens(access_token="user-token")),
                account_list=Mock(
                    return_value=[
                        ProviderAccount(
                            platform="facebook",
                            external_account_id="page-123",
                            display_name="Owner Page",
                            access_token="page-token",
                            provider_data={"page_id": "page-123"},
                        )
                    ]
                ),
                subscribe_webhook=Mock(
                    side_effect=IntegrationError(
                        "Subscription unavailable.",
                        code="provider_rejected_request",
                    )
                ),
            )
            with patch("core.integrations.views.get_provider", return_value=provider):
                response = APIClient().get(
                    "/api/integrations/facebook/callback/",
                    {"state": state_value, "code": "authorization-code"},
                )

            self.assertEqual(response.status_code, 302)
            account = ConnectedAccount.objects.get(
                owner=self.owner,
                platform="facebook",
                external_account_id="page-123",
            )
            self.assertTrue(account.configured)
            self.assertEqual(account.provider_data["webhook_status"], "polling_only")
            self.assertEqual(
                account.provider_data["webhook_error_code"],
                "provider_rejected_request",
            )
            provider.subscribe_webhook.assert_called_once_with(account)

    def test_oauth_state_is_single_use(self):
        with override_settings(SOCIAL_TOKEN_ENCRYPTION_KEY=self.encryption_key):
            state_value = "one-time-state"
            OAuthState.objects.create(
                owner=self.owner,
                platform="x",
                state_hash=hashlib.sha256(state_value.encode("utf-8")).hexdigest(),
            )
            owner, _ = _consume_state("x", state_value)
            self.assertEqual(owner, self.owner)
            with self.assertRaises(IntegrationError):
                _consume_state("x", state_value)

    def test_expired_access_token_is_refreshed_and_persisted(self):
        with override_settings(SOCIAL_TOKEN_ENCRYPTION_KEY=self.encryption_key):
            account = ConnectedAccount.objects.create(
                owner=self.owner,
                platform="x",
                external_account_id="123",
                display_name="Owner",
                configured=True,
                access_token="expired-access",
                refresh_token="refresh-secret",
                token_expires_at=timezone.now() - timedelta(seconds=1),
            )
            provider = OAuthProvider()
            refreshed = OAuthTokens(
                access_token="new-access",
                refresh_token="new-refresh",
                expires_in=3600,
            )
            with patch.object(provider, "refresh", return_value=refreshed) as refresh:
                self.assertEqual(provider.access_token_for(account), "new-access")

            refresh.assert_called_once_with(account)
            account.refresh_from_db()
            self.assertEqual(account.access_token, "new-access")
            self.assertEqual(account.refresh_token, "new-refresh")
            self.assertGreater(account.token_expires_at, timezone.now())

    def test_x_metrics_reads_public_account_metrics(self):
        provider = XProvider()
        account = type(
            "Account",
            (),
            {"external_account_id": "123"},
        )()
        with (
            patch.object(provider, "token_headers", return_value={"Authorization": "Bearer token"}),
            patch(
                "core.integrations.x.request_json",
                return_value=(
                    {"data": {"public_metrics": {"followers_count": 12, "tweet_count": 34}}},
                    None,
                ),
            ) as request,
        ):
            metrics = provider.sync_metrics(account)

        self.assertEqual(metrics, {"followers_count": 12, "tweet_count": 34})
        self.assertEqual(request.call_args.kwargs["params"], {"user.fields": "public_metrics"})

    def test_meta_webhook_subscription_uses_platform_comment_fields(self):
        for provider, account_id, expected_field in (
            (FacebookProvider(), "page-123", "feed"),
            (InstagramProvider(), "instagram-123", "comments"),
        ):
            account = SimpleNamespace(external_account_id=account_id)
            with (
                patch.object(provider, "token_headers", return_value={"Authorization": "Bearer token"}),
                patch(
                    "core.integrations.meta.request_json",
                    return_value=({"success": True}, None),
                ) as request,
            ):
                self.assertTrue(provider.subscribe_webhook(account))
            self.assertEqual(
                request.call_args.kwargs["data"],
                {"subscribed_fields": expected_field},
            )

    def test_account_comments_are_owner_scoped(self):
        account = ConnectedAccount.objects.create(
            owner=self.owner,
            platform="facebook",
            external_account_id="page-123",
            display_name="Owner Page",
            configured=True,
        )
        client = APIClient()
        client.force_login(self.owner)
        provider = type(
            "FakeProvider",
            (),
            {
                "list_comments": lambda self, account, post_id: [
                    {"id": "comment-1", "text": "Test"}
                ]
            },
        )()
        with patch("core.views.get_provider", return_value=provider):
            response = client.get(
                f"/api/accounts/{account.pk}/comments/",
                {"post_id": "post-123"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"][0]["id"], "comment-1")

        other_user = User.objects.create_user(
            username="other-social-owner",
            email="other-social-owner@example.com",
            password="Strong-Local-Password-1!",
        )
        other_client = APIClient()
        other_client.force_login(other_user)
        denied = other_client.get(
            f"/api/accounts/{account.pk}/comments/",
            {"post_id": "post-123"},
        )
        self.assertEqual(denied.status_code, 404)

    def test_disconnect_clears_tokens_but_preserves_account_record(self):
        with override_settings(SOCIAL_TOKEN_ENCRYPTION_KEY=self.encryption_key):
            account = ConnectedAccount.objects.create(
                owner=self.owner,
                platform="x",
                external_account_id="123",
                display_name="Owner",
                configured=True,
                access_token="access-secret",
                refresh_token="refresh-secret",
                scopes=["tweet.read"],
            )
            client = APIClient()
            client.force_login(self.owner)
            response = client.post(f"/api/accounts/{account.pk}/disconnect/")

            self.assertEqual(response.status_code, 200)
            account.refresh_from_db()
            self.assertFalse(account.configured)
            self.assertEqual(account.access_token, "")
            self.assertEqual(account.refresh_token, "")
            self.assertEqual(account.scopes, [])
