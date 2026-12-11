import os
import subprocess
import sys
import tempfile
import time
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from core.media_urls import (
    PUBLIC_MEDIA_MAX_AGE_SECONDS,
    signed_public_media_path,
)
from core.models import ConnectedAccount, Content, Draft, Media, PublishingAttempt
from core.tasks import publish_one


class AuthenticationTests(APITestCase):
    def setUp(self):
        self.owner=User.objects.create_user(username="different-username",email="owner@example.com",password="Strong-Local-Password-1!")
    def test_private_endpoint_requires_authentication(self):
        response=self.client.get("/api/drafts/")
        self.assertEqual(response.status_code,403)
    def test_login_and_me(self):
        response=self.client.post("/api/auth/login/",{"email":"owner@example.com","password":"Strong-Local-Password-1!"})
        self.assertEqual(response.status_code,200)
        response=self.client.get("/api/auth/me/")
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.data["email"],"owner@example.com")

    def test_login_requires_csrf_cookie_and_header(self):
        client=APIClient(enforce_csrf_checks=True)
        rejected=client.post("/api/auth/login/",{"email":"owner@example.com","password":"Strong-Local-Password-1!"})
        self.assertEqual(rejected.status_code,403)
        bootstrap=client.get("/api/auth/csrf/")
        self.assertEqual(bootstrap.status_code,200)
        token=client.cookies["csrftoken"].value
        accepted=client.post(
            "/api/auth/login/",
            {"email":"owner@example.com","password":"Strong-Local-Password-1!"},
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(accepted.status_code,200)

    def test_production_secret_key_is_required(self):
        env=os.environ.copy()
        env["DJANGO_DEBUG"]="false"
        env.pop("DJANGO_SECRET_KEY",None)
        backend_dir=Path(__file__).resolve().parents[2]
        result=subprocess.run(
            [sys.executable,"-c","import social_agent.settings"],
            cwd=backend_dir,env=env,capture_output=True,text=True,
        )
        self.assertNotEqual(result.returncode,0)
        self.assertIn("DJANGO_SECRET_KEY must be configured",result.stderr)

    def test_production_settings_enable_secure_cookies_redirects_and_redis_cache(self):
        env=os.environ.copy()
        env.update({
            "DJANGO_DEBUG":"false",
            "DJANGO_SECRET_KEY":"test-production-secret-" * 3,
            "SOCIAL_TOKEN_ENCRYPTION_KEY":"test-encryption-key",
            "DJANGO_ALLOWED_HOSTS":"social.example.test",
            "CSRF_TRUSTED_ORIGINS":"https://social.example.test",
            "CACHE_URL":"redis://localhost:6379/1",
            "DATABASE_URL":"postgresql://test:test-password@localhost:5432/test",
        })
        env.pop("SENTRY_DSN",None)
        backend_dir=Path(__file__).resolve().parents[2]
        result=subprocess.run(
            [
                sys.executable,
                "-c",
                "from django.conf import settings; assert settings.SECURE_SSL_REDIRECT; "
                "assert settings.SESSION_COOKIE_SECURE; "
                "assert settings.CACHES['default']['LOCATION'] == 'redis://localhost:6379/1'",
            ],
            cwd=backend_dir,env=env,capture_output=True,text=True,
        )
        self.assertEqual(result.returncode,0,result.stderr)

    def test_sentry_exception_test_route_is_not_exposed(self):
        response=self.client.get("/sentry-debug/")
        self.assertEqual(response.status_code,404)

class PublicMediaTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="media-owner",
            email="media-owner@example.com",
            password="Strong-Local-Password-1!",
        )

    def test_public_media_requires_a_valid_unexpired_signature_and_jpeg(self):
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                media = Media.objects.create(
                    owner=self.owner,
                    file=SimpleUploadedFile(
                        "selected.jpg",
                        b"image bytes",
                        content_type="image/jpeg",
                    ),
                    content_type="image/jpeg",
                )
                anonymous_client = APIClient()
                signed_url = signed_public_media_path(media.pk)
                response = anonymous_client.get(signed_url)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Content-Type"], "image/jpeg")
                self.assertEqual(b"".join(response.streaming_content), b"image bytes")

                token = signed_url.split("token=", 1)[1]
                tampered_url = f"{signed_url[:-len(token)]}{token}x"
                self.assertEqual(anonymous_client.get(tampered_url).status_code, 404)

                with patch(
                    "django.core.signing.time.time",
                    return_value=time.time() - PUBLIC_MEDIA_MAX_AGE_SECONDS - 1,
                ):
                    expired_url = signed_public_media_path(media.pk)
                self.assertEqual(anonymous_client.get(expired_url).status_code, 404)

                non_image = Media.objects.create(
                    owner=self.owner,
                    file=SimpleUploadedFile(
                        "private.txt",
                        b"private",
                        content_type="text/plain",
                    ),
                    content_type="text/plain",
                )
                self.assertEqual(
                    anonymous_client.get(signed_public_media_path(non_image.pk)).status_code,
                    404,
                )

    def test_cloudinary_upload_stores_private_asset_metadata(self):
        self.client.force_login(self.owner)
        uploaded_file = SimpleUploadedFile(
            "selected.jpg",
            b"image bytes",
            content_type="image/jpeg",
        )
        with (
            patch("social_apps.media_library.views.cloudinary_is_configured", return_value=True),
            patch(
                "social_apps.media_library.views.upload_to_cloudinary",
                return_value={
                    "public_id": "social_media_handler/random-id",
                    "resource_type": "image",
                    "format": "jpg",
                },
            ),
        ):
            response = self.client.post(
                "/api/media/",
                {"file": uploaded_file},
                format="multipart",
            )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["filename"], "selected.jpg")
        media = Media.objects.get(pk=response.data["id"])
        self.assertFalse(media.file.name)
        self.assertEqual(media.cloudinary_public_id, "social_media_handler/random-id")
        self.assertEqual(media.cloudinary_resource_type, "image")
        self.assertEqual(media.cloudinary_format, "jpg")

    def test_media_upload_without_cloudinary_keeps_local_storage(self):
        self.client.force_login(self.owner)
        with tempfile.TemporaryDirectory() as media_root:
            with (
                override_settings(MEDIA_ROOT=media_root),
                patch("social_apps.media_library.views.cloudinary_is_configured", return_value=False),
            ):
                response = self.client.post(
                    "/api/media/",
                    {
                        "file": SimpleUploadedFile(
                            "local.jpg",
                            b"image bytes",
                            content_type="image/jpeg",
                        )
                    },
                    format="multipart",
                )

                self.assertEqual(response.status_code, 201)
                self.assertEqual(response.data["filename"], "local.jpg")
                media = Media.objects.get(pk=response.data["id"])
                self.assertTrue(media.file.storage.exists(media.file.name))

    def test_signed_media_endpoint_fetches_private_cloudinary_assets(self):
        media = Media.objects.create(
            owner=self.owner,
            original_filename="selected.jpg",
            content_type="image/jpeg",
            cloudinary_public_id="social_media_handler/random-id",
            cloudinary_resource_type="image",
            cloudinary_format="jpg",
        )
        with patch("social_apps.media_library.views.fetch_from_cloudinary", return_value=b"image bytes") as fetch:
            response = APIClient().get(signed_public_media_path(media.pk))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"image bytes")
        fetch.assert_called_once_with(media)


class DraftTests(APITestCase):
    def setUp(self):
        self.owner=User.objects.create_user(username="owner@example.com",email="owner@example.com",password="Strong-Local-Password-1!")
        self.account=ConnectedAccount.objects.create(owner=self.owner,platform="x",external_account_id="test",display_name="Test")
        self.client.force_login(self.owner)
    def test_unconfigured_publish_fails_explicitly(self):
        draft=Draft.objects.create(owner=self.owner,account=self.account,text="Hello")
        with patch("social_apps.publishing.services.publish_one.apply_async", return_value=SimpleNamespace(id="task-id")):
            response=self.client.post(f"/api/drafts/{draft.id}/publish/")
        self.assertEqual(response.status_code,202)
        self.assertTrue(response.data["queued"])
        draft.refresh_from_db()
        self.assertEqual(draft.status,"publishing")
        result=publish_one.run(draft.id, claimed=True)
        self.assertFalse(result["success"])
        draft.refresh_from_db()
        self.assertEqual(draft.status,"failed")
    def test_owner_cannot_use_another_accounts_draft(self):
        other=User.objects.create_user(username="other@example.com",email="other@example.com",password="Strong-Local-Password-1!")
        account=ConnectedAccount.objects.create(owner=other,platform="x",external_account_id="other",display_name="Other")
        draft=Draft.objects.create(owner=other,account=account,text="Secret")
        response=self.client.get(f"/api/drafts/{draft.id}/")
        self.assertEqual(response.status_code,404)

    def test_owner_cannot_attach_another_users_media(self):
        from core.models import Media

        other=User.objects.create_user(username="other-media@example.com",email="other-media@example.com",password="Strong-Local-Password-1!")
        media=Media.objects.create(owner=other,file="uploads/private.jpg")
        response=self.client.post(
            "/api/drafts/",
            {"account":self.account.id,"text":"Test","media":[media.id]},
            format="json",
        )
        self.assertEqual(response.status_code,400)
        self.assertIn("media",response.data)

    def test_draft_can_be_scheduled_with_timezone(self):
        draft=Draft.objects.create(owner=self.owner,account=self.account,text="Schedule me")
        scheduled=timezone.now()+timedelta(days=1)
        response=self.client.post(
            f"/api/drafts/{draft.id}/schedule/",
            {"scheduled_for":scheduled.isoformat()},
            format="json",
        )
        self.assertEqual(response.status_code,200)
        draft.refresh_from_db()
        self.assertEqual(draft.status,"scheduled")

    def test_publishing_draft_cannot_be_scheduled_edited_or_deleted(self):
        draft=Draft.objects.create(owner=self.owner,account=self.account,text="In progress",status="publishing")
        scheduled=self.client.post(
            f"/api/drafts/{draft.id}/schedule/",
            {"scheduled_for":(timezone.now()+timedelta(days=1)).isoformat()},
            format="json",
        )
        edited=self.client.patch(
            f"/api/drafts/{draft.id}/",
            {"text":"Changed"},
            format="json",
        )
        deleted=self.client.delete(f"/api/drafts/{draft.id}/")
        self.assertEqual(scheduled.status_code,409)
        self.assertEqual(edited.status_code,400)
        self.assertEqual(deleted.status_code,400)
        draft.refresh_from_db()
        self.assertEqual(draft.text,"In progress")
        self.assertEqual(draft.status,"publishing")

    def test_schedule_rejects_timezone_missing_or_past_dates(self):
        draft=Draft.objects.create(owner=self.owner,account=self.account,text="Invalid schedule")
        missing_timezone=self.client.post(
            f"/api/drafts/{draft.id}/schedule/",
            {"scheduled_for":"2030-01-01T10:00:00"},
            format="json",
        )
        self.assertEqual(missing_timezone.status_code,400)
        past=self.client.post(
            f"/api/drafts/{draft.id}/schedule/",
            {"scheduled_for":(timezone.now()-timedelta(days=1)).isoformat()},
            format="json",
        )
        self.assertEqual(past.status_code,400)

    def test_cross_platform_content_creates_distinct_versions_and_queues_them(self):
        self.account.configured=True
        self.account.save(update_fields=["configured"])
        facebook=ConnectedAccount.objects.create(
            owner=self.owner,
            platform="facebook",
            external_account_id="page-123",
            display_name="Facebook",
            configured=True,
        )
        response=self.client.post(
            "/api/contents/",
            {
                "source_text":"One original idea.",
                "variants":[
                    {"account":self.account.id,"text":"A concise X version."},
                    {
                        "account":facebook.id,
                        "text":"A conversational Facebook version.",
                        "scheduled_for":(timezone.now()+timedelta(days=1)).isoformat(),
                    },
                ],
            },
            format="json",
        )
        self.assertEqual(response.status_code,201,response.data)
        content=Content.objects.get(owner=self.owner)
        posts=list(content.platform_posts.order_by("account_id"))
        self.assertEqual(len(posts),2)
        self.assertEqual({post.text for post in posts},{
            "A concise X version.",
            "A conversational Facebook version.",
        })
        self.assertTrue(all(post.content_id==content.id for post in posts))
        self.assertEqual(
            {post.status for post in posts},
            {"draft","scheduled"},
        )

        with patch(
            "social_apps.publishing.services.publish_one.apply_async",
            side_effect=[
                SimpleNamespace(id="task-x"),
                SimpleNamespace(id="task-facebook"),
            ],
        ) as queue:
            published=self.client.post(f"/api/contents/{content.id}/publish/",{},format="json")
        self.assertEqual(published.status_code,202)
        self.assertEqual(published.data["queued_count"],2)
        self.assertEqual(queue.call_count,2)
        self.assertEqual(PublishingAttempt.objects.filter(draft__content=content).count(),2)

    def test_platform_versions_are_owner_scoped_and_validate_accounts(self):
        other=User.objects.create_user(
            username="other-content@example.com",
            email="other-content@example.com",
            password="Strong-Local-Password-1!",
        )
        other_account=ConnectedAccount.objects.create(
            owner=other,
            platform="x",
            external_account_id="other-x",
            display_name="Other X",
            configured=True,
        )
        denied=self.client.post(
            "/api/contents/",
            {
                "source_text":"Private",
                "variants":[{"account":other_account.id,"text":"Private version"}],
            },
            format="json",
        )
        self.assertEqual(denied.status_code,400)
        self.assertFalse(Content.objects.exists())

        self.account.configured=True
        self.account.save(update_fields=["configured"])
        other_media=User.objects.create_user(
            username="other-media-content@example.com",
            email="other-media-content@example.com",
            password="Strong-Local-Password-1!",
        )
        from core.models import Media
        private_asset=Media.objects.create(owner=other_media,file="uploads/private.jpg")
        denied_media=self.client.post(
            "/api/contents/",
            {
                "source_text":"No cross-owner media.",
                "variants":[
                    {"account":self.account.id,"text":"A version.","media":[private_asset.id]},
                ],
            },
            format="json",
        )
        self.assertEqual(denied_media.status_code,400)
        self.assertFalse(Content.objects.exists())

    def test_caption_generation_accepts_only_supported_platform_adaptation(self):
        with patch(
            "social_apps.publishing.views.generate_platform_draft",
            return_value={"available":True,"draft":"Adapted caption","reason":"Draft only"},
        ) as generate_caption:
            response=self.client.post(
                "/api/ai/draft/",
                {"prompt":"The original idea.","platform":"instagram"},
                format="json",
            )
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.data["draft"],"Adapted caption")
        generate_caption.assert_called_once_with("The original idea.","instagram")

        unsupported=self.client.post(
            "/api/ai/draft/",
            {"prompt":"The original idea.","platform":"unknown"},
            format="json",
        )
        self.assertEqual(unsupported.status_code,400)

    def test_unknown_publication_result_requires_explicit_retry_confirmation(self):
        self.account.configured=True
        self.account.save(update_fields=["configured"])
        draft=Draft.objects.create(owner=self.owner,account=self.account,text="Publish once")
        with patch(
            "social_apps.publishing.services.publish_one.apply_async",
            return_value=SimpleNamespace(id="task-id"),
        ):
            queued=self.client.post(f"/api/drafts/{draft.id}/publish/",{},format="json")
        self.assertEqual(queued.status_code,202)
        attempt=PublishingAttempt.objects.get(draft=draft)
        with patch(
            "social_apps.publishing.adapters.OfficialProviderAdapter.publish",
            return_value=SimpleNamespace(
                success=False,
                message="The provider timed out.",
                external_post_id="",
                code="provider_timeout",
            ),
        ):
            outcome=publish_one.run(
                draft.id,
                claimed=True,
                attempt_id=attempt.id,
            )
        self.assertFalse(outcome["success"])
        attempt.refresh_from_db()
        self.assertEqual(attempt.status,"unknown")
        self.assertFalse(attempt.safe_to_retry)

        blocked=self.client.post(f"/api/drafts/{draft.id}/publish/",{},format="json")
        self.assertEqual(blocked.status_code,409)
        with patch(
            "social_apps.publishing.services.publish_one.apply_async",
            return_value=SimpleNamespace(id="retry-task"),
        ):
            confirmed=self.client.post(
                f"/api/drafts/{draft.id}/publish/",
                {"confirm_not_published":True},
                format="json",
            )
        self.assertEqual(confirmed.status_code,202)
        self.assertEqual(PublishingAttempt.objects.filter(draft=draft).count(),2)
