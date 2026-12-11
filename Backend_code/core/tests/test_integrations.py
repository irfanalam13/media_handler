import hashlib
import os
from datetime import date, timedelta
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
from core.integrations.views import _consume_state
from core.integrations.x import XProvider
from core.models import ConnectedAccount, Draft, Media, OAuthState
from platforms.facebook.providers import FacebookProvider
from platforms.instagram.providers import InstagramProvider
from platforms.linkedin.providers import LinkedInProvider
from platforms.tiktok.providers import TikTokProvider
from platforms.youtube.providers import YouTubeProvider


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
        self.assertIn("read_insights", facebook_scopes)
        self.assertNotIn("instagram_basic", facebook_scopes)
        self.assertIn("instagram_content_publish", instagram_scopes)
        self.assertIn("instagram_manage_insights", instagram_scopes)
        self.assertNotIn("pages_manage_posts", instagram_scopes)

    def test_tiktok_video_discovery_uses_video_list_and_returns_cursor(self):
        account = SimpleNamespace(access_token="token", external_account_id="creator-123")
        provider = TikTokProvider()
        payload = {
            "data": {
                "videos": [
                    {
                        "id": "video-123",
                        "title": "Title",
                        "video_description": "Description",
                        "create_time": 1796817600,
                        "share_url": "https://www.tiktok.com/@creator/video/123",
                        "view_count": 1234,
                    }
                ],
                "cursor": 20,
                "has_more": True,
            },
            "error": {"code": "ok"},
        }
        with (
            patch.object(provider, "token_headers", return_value={"Authorization": "Bearer token"}),
            patch("platforms.tiktok.providers.request_json", return_value=(payload, None)) as request,
        ):
            result = provider.list_posts_page(account, cursor="10")

        self.assertIn("video.list", provider.scopes)
        self.assertEqual(result["next_cursor"], "20")
        self.assertEqual(result["results"][0]["id"], "video-123")
        self.assertEqual(result["results"][0]["metrics"]["view_count"], 1234)
        self.assertEqual(request.call_args.kwargs["json"], {"max_count": 20, "cursor": 10})
        self.assertIn("view_count", request.call_args.kwargs["params"]["fields"])

    def test_facebook_daily_views_use_page_insights_and_require_scope(self):
        provider = FacebookProvider()
        account = SimpleNamespace(
            access_token="token",
            external_account_id="page-123",
            scopes=["read_insights"],
        )
        response = (
            {
                "data": [
                    {
                        "name": "page_media_view",
                        "values": [
                            {"value": 21, "end_time": "2026-03-01T08:00:00+0000"}
                        ],
                    }
                ]
            },
            None,
        )
        with (
            patch.object(provider, "token_headers", return_value={"Authorization": "Bearer token"}),
            patch("platforms.facebook.providers.request_json", return_value=response) as request,
        ):
            result = provider.sync_view_analytics(
                account,
                start_date=date(2026, 3, 1),
                end_date=date(2026, 3, 1),
                post_ids=[],
            )

        self.assertEqual(result["history"], [{"date": "2026-03-01", "views": 21}])
        self.assertEqual(request.call_args.kwargs["params"]["metric"], "page_media_view")

        account.scopes = []
        result = provider.sync_view_analytics(
            account,
            start_date=date(2026, 3, 1),
            end_date=date(2026, 3, 1),
            post_ids=[],
        )
        self.assertEqual(result["status"], "requires_reconnect")

    def test_instagram_daily_and_post_views_are_normalized(self):
        provider = InstagramProvider()
        account = SimpleNamespace(
            access_token="token",
            external_account_id="instagram-123",
            scopes=["instagram_manage_insights"],
        )
        responses = [
            ({"data": [{"name": "views", "total_value": {"value": 13}}]}, None),
            ({"data": [{"name": "views", "total_value": {"value": 42}}]}, None),
            ({"data": [{"name": "views", "total_value": {"value": 75}}]}, None),
            ({"data": [{"name": "views", "total_value": {"value": 150}}]}, None),
            ({"data": [{"name": "total_views", "values": [{"value": 44}]}]}, None),
        ]
        with (
            patch.object(provider, "token_headers", return_value={"Authorization": "Bearer token"}),
            patch("platforms.instagram.providers.request_json", side_effect=responses) as request,
        ):
            result = provider.sync_view_analytics(
                account,
                start_date=date(2026, 3, 1),
                end_date=date(2026, 3, 1),
                post_ids=["media-1"],
            )

        self.assertEqual(
            result["period_totals"],
            {"1": 13, "7": 42, "30": 75, "365": 150},
        )
        self.assertEqual(result["post_views"], [{"post_id": "media-1", "views": 44}])
        self.assertEqual(request.call_args_list[-1].kwargs["params"]["period"], "total_over_range")

    def test_youtube_view_sync_uses_analytics_scope_and_batches_video_totals(self):
        provider = YouTubeProvider()
        account = SimpleNamespace(
            access_token="token",
            external_account_id="channel-123",
            scopes=[
                "https://www.googleapis.com/auth/youtube.readonly",
            ],
        )
        responses = [
            ({"rows": [["2026-03-01", 100]]}, None),
            (
                {"items": [{"id": "video-1", "statistics": {"viewCount": "55"}}]},
                None,
            ),
        ]
        with (
            patch.object(provider, "token_headers", return_value={"Authorization": "Bearer token"}),
            patch("platforms.youtube.providers.request_json", side_effect=responses),
        ):
            result = provider.sync_view_analytics(
                account,
                start_date=date(2026, 3, 1),
                end_date=date(2026, 3, 4),
                post_ids=["video-1"],
            )

        self.assertEqual(result["history"], [{"date": "2026-03-01", "views": 100}])
        self.assertEqual(result["post_views"], [{"post_id": "video-1", "views": 55}])
        self.assertIn("https://www.googleapis.com/auth/youtube.readonly", YouTubeProvider.scopes)

    def test_linkedin_post_pagination_requires_read_scope_and_advances_offset(self):
        provider = LinkedInProvider()
        account = SimpleNamespace(
            access_token="token",
            external_account_id="member-123",
            provider_data={},
            scopes=["r_member_social"],
        )
        with (
            patch.object(provider, "token_headers", return_value={"Authorization": "Bearer token"}),
            patch(
                "platforms.linkedin.providers.request_json",
                return_value=(
                    {
                        "elements": [{"id": "urn:li:share:post-1", "commentary": "Post"}],
                        "paging": {"count": 100, "total": 250},
                    },
                    None,
                ),
            ) as request,
        ):
            result = provider.list_posts_page(account, cursor="100")

        self.assertEqual(result["next_cursor"], "200")
        self.assertEqual(request.call_args.kwargs["params"]["start"], 100)

        account.scopes = ["openid", "w_member_social"]
        with self.assertRaises(IntegrationError) as raised:
            provider.list_posts_page(account)
        self.assertEqual(raised.exception.code, "missing_scope")

    def test_youtube_upload_and_comment_pages_keep_provider_cursors(self):
        account = SimpleNamespace(access_token="token", external_account_id="channel-123")
        provider = YouTubeProvider()
        responses = [
            ({"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "uploads-123"}}}]}, None),
            (
                {
                    "items": [
                        {
                            "snippet": {
                                "resourceId": {"videoId": "video-123"},
                                "title": "Video title",
                                "publishedAt": "2026-12-09T12:00:00Z",
                            }
                        }
                    ],
                    "nextPageToken": "next-upload-page",
                },
                None,
            ),
            (
                {"items": [], "nextPageToken": "next-comment-page"},
                None,
            ),
        ]
        with (
            patch.object(provider, "token_headers", return_value={"Authorization": "Bearer token"}),
            patch("platforms.youtube.providers.request_json", side_effect=responses) as request,
        ):
            posts = provider.list_posts_page(account, cursor="upload-page")
            comments = provider.list_comments_page(account, "video-123", cursor="comment-page")

        self.assertEqual(posts["next_cursor"], "next-upload-page")
        self.assertEqual(comments["next_cursor"], "next-comment-page")
        self.assertEqual(request.call_args_list[1].kwargs["params"]["pageToken"], "upload-page")
        self.assertEqual(request.call_args_list[2].kwargs["params"]["pageToken"], "comment-page")

    def test_meta_post_discovery_preserves_page_cursors(self):
        for platform, provider_class in (
            ("facebook", FacebookProvider),
            ("instagram", InstagramProvider),
        ):
            with self.subTest(platform=platform):
                provider = provider_class()
                account = SimpleNamespace(
                    access_token="token",
                    external_account_id=f"{platform}-123",
                )
                response = {
                    "data": [{"id": f"{platform}-post-1"}],
                    "paging": {
                        "next": "https://graph.example/next",
                        "cursors": {"after": "next-cursor"},
                    },
                }
                with (
                    patch.object(
                        provider,
                        "token_headers",
                        return_value={"Authorization": "Bearer token"},
                    ),
                    patch(
                        f"platforms.{platform}.providers.request_json",
                        return_value=(response, None),
                    ) as request,
                ):
                    page = provider.list_posts_page(account, cursor="previous-cursor")

                self.assertEqual(page["next_cursor"], "next-cursor")
                self.assertEqual(
                    request.call_args.kwargs["params"]["after"],
                    "previous-cursor",
                )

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
                "platforms.instagram.providers.signed_cloudinary_delivery_url",
                return_value="https://res.cloudinary.com/test-cloud/image/authenticated/s--signature--/v1/social_media_handler/random-id.jpg",
            ) as signed_url,
            patch(
                "platforms.instagram.providers.request_json",
                side_effect=[({"id": "container-123"}, None), ({"id": "post-123"}, None)],
            ) as request,
            patch("platforms.instagram.providers.time.sleep"),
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
                "platforms.x.providers.request_json",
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
            provider_module = (
                "platforms.facebook.providers"
                if provider.platform == "facebook"
                else "platforms.instagram.providers"
            )
            with (
                patch.object(provider, "token_headers", return_value={"Authorization": "Bearer token"}),
                patch(
                    f"{provider_module}.request_json",
                    return_value=({"success": True}, None),
                ) as request,
            ):
                self.assertTrue(provider.subscribe_webhook(account))
            self.assertEqual(
                request.call_args.kwargs["data"],
                {"subscribed_fields": expected_field},
            )

    def test_meta_account_discovery_is_platform_specific(self):
        tokens = OAuthTokens(access_token="user-token", scopes=("pages_show_list",))
        page_data = {
            "data": [
                {
                    "id": "page-123",
                    "name": "Owner Page",
                    "access_token": "page-token",
                    "instagram_business_account": {
                        "id": "instagram-456",
                        "username": "owner.instagram",
                    },
                }
            ]
        }

        with patch("platforms.meta.request_json", return_value=(page_data, None)):
            facebook_accounts = FacebookProvider().account_list(tokens)
        with patch("platforms.meta.request_json", return_value=(page_data, None)):
            instagram_accounts = InstagramProvider().account_list(tokens)

        self.assertEqual(
            [(account.platform, account.external_account_id) for account in facebook_accounts],
            [("facebook", "page-123")],
        )
        self.assertEqual(
            [(account.platform, account.external_account_id) for account in instagram_accounts],
            [("instagram", "instagram-456")],
        )
        self.assertEqual(instagram_accounts[0].access_token, "page-token")
        self.assertEqual(
            instagram_accounts[0].provider_data,
            {"page_id": "page-123", "instagram_account_id": "instagram-456"},
        )

    def test_instagram_comments_replies_and_metrics_use_instagram_api_contracts(self):
        provider = InstagramProvider()
        account = SimpleNamespace(external_account_id="instagram-123")
        responses = [
            (
                {
                    "data": [
                        {
                            "id": "comment-123",
                            "text": "Great photo!",
                            "username": "follower",
                            "timestamp": "2026-12-11T00:00:00+0000",
                        }
                    ]
                },
                None,
            ),
            ({"id": "reply-123"}, None),
            ({"followers_count": 42, "media_count": 11}, None),
        ]
        with (
            patch.object(provider, "token_headers", return_value={"Authorization": "Bearer token"}),
            patch("platforms.instagram.providers.request_json", side_effect=responses) as request,
        ):
            comments = provider.list_comments(account, "media-123")
            reply_id = provider.reply_to_comment(
                account,
                "media-123",
                "comment-123",
                "Thank you!",
            )
            metrics = provider.sync_metrics(account)

        self.assertEqual(
            comments,
            [
                {
                    "id": "comment-123",
                    "text": "Great photo!",
                    "author": "follower",
                    "created_at": "2026-12-11T00:00:00+0000",
                }
            ],
        )
        self.assertEqual(reply_id, "reply-123")
        self.assertEqual(metrics, {"followers_count": 42, "media_count": 11})
        self.assertTrue(request.call_args_list[1].args[1].endswith("/comment-123/replies"))
        self.assertEqual(
            request.call_args_list[2].kwargs["params"],
            {"fields": "id,username,followers_count,media_count"},
        )

    def test_instagram_stories_and_reels_use_their_own_container_types(self):
        account = ConnectedAccount.objects.create(
            owner=self.owner,
            platform="instagram",
            external_account_id="instagram-123",
            display_name="Owner Instagram",
            configured=True,
        )
        provider = InstagramProvider()
        for content_format, content_type, media_type, url_field in (
            ("story", "image/jpeg", "STORIES", "image_url"),
            ("reel", "video/mp4", "REELS", "video_url"),
        ):
            media = Media.objects.create(
                owner=self.owner,
                original_filename=f"{content_format}.{content_type.split('/')[-1]}",
                content_type=content_type,
                cloudinary_public_id=f"social_media_handler/{content_format}",
                cloudinary_resource_type=content_type.split("/")[0],
                cloudinary_format=content_type.split("/")[-1],
            )
            draft = Draft.objects.create(
                owner=self.owner,
                account=account,
                text="Caption",
                content_format=content_format,
            )
            draft.media.add(media)
            with (
                patch.dict(
                    os.environ,
                    {"PUBLIC_MEDIA_BASE_URL": "https://res.cloudinary.com/test-cloud"},
                ),
                patch.object(
                    provider,
                    "token_headers",
                    return_value={"Authorization": "Bearer token"},
                ),
                patch(
                    "platforms.instagram.providers.signed_cloudinary_delivery_url",
                    return_value=f"https://res.cloudinary.com/test-cloud/{content_format}",
                ),
                patch(
                    "platforms.instagram.providers.request_json",
                    side_effect=[
                        ({"id": "container-123"}, None),
                        *(
                            [({"status_code": "FINISHED"}, None)]
                            if content_type.startswith("video/")
                            else []
                        ),
                        ({"id": "post-123"}, None),
                    ],
                ) as request,
                patch("platforms.instagram.providers.time.sleep"),
            ):
                self.assertEqual(provider.publish(account, draft), "post-123")

            create_data = request.call_args_list[0].kwargs["data"]
            self.assertEqual(create_data["media_type"], media_type)
            self.assertIn(url_field, create_data)
            if content_format == "story":
                self.assertNotIn("caption", create_data)
            else:
                self.assertEqual(create_data["caption"], "Caption")

    def test_facebook_reel_upload_uses_the_reels_api_flow(self):
        account = ConnectedAccount.objects.create(
            owner=self.owner,
            platform="facebook",
            external_account_id="page-123",
            display_name="Owner Page",
            configured=True,
        )
        media = Media.objects.create(
            owner=self.owner,
            original_filename="reel.mp4",
            content_type="video/mp4",
            cloudinary_public_id="social_media_handler/reel",
            cloudinary_resource_type="video",
            cloudinary_format="mp4",
        )
        draft = Draft.objects.create(
            owner=self.owner,
            account=account,
            text="Reel description",
            content_format="reel",
        )
        draft.media.add(media)
        provider = FacebookProvider()
        with (
            patch.dict(
                os.environ,
                {"PUBLIC_MEDIA_BASE_URL": "https://res.cloudinary.com/test-cloud"},
            ),
            patch.object(
                provider,
                "token_headers",
                return_value={"Authorization": "Bearer token"},
            ),
            patch.object(provider, "access_token_for", return_value="page-token"),
            patch(
                "platforms.facebook.providers.signed_cloudinary_delivery_url",
                return_value="https://res.cloudinary.com/test-cloud/reel.mp4",
            ),
            patch(
                "platforms.facebook.providers.request_json",
                side_effect=[
                    ({"video_id": "video-123"}, None),
                    ({"success": True}, None),
                    ({"success": True}, None),
                ],
            ) as request,
        ):
            self.assertEqual(provider.publish(account, draft), "video-123")

        self.assertIn("/video_reels", request.call_args_list[0].args[1])
        self.assertEqual(
            request.call_args_list[1].kwargs["headers"]["file_url"],
            "https://res.cloudinary.com/test-cloud/reel.mp4",
        )
        self.assertEqual(
            request.call_args_list[2].kwargs["data"],
            {
                "upload_phase": "finish",
                "video_id": "video-123",
                "video_state": "PUBLISHED",
                "description": "Reel description",
            },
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
                "list_comments_page": Mock(
                    return_value={
                        "results": [{"id": "comment-1", "text": "Test"}],
                        "next_cursor": "comment-cursor-2",
                    }
                )
            },
        )()
        with patch("social_apps.accounts.views.get_provider", return_value=provider):
            response = client.get(
                f"/api/accounts/{account.pk}/comments/",
                {"post_id": "post-123", "cursor": "comment-cursor-1"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"][0]["id"], "comment-1")
        self.assertEqual(response.data["next_cursor"], "comment-cursor-2")
        provider.list_comments_page.assert_called_once_with(
            account,
            "post-123",
            cursor="comment-cursor-1",
        )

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
