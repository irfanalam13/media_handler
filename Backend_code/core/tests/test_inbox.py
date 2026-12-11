import hashlib
import hmac
import json
import os
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core.inbox import process_meta_webhook, sync_account_interactions, upsert_interaction
from core.integrations.base import IntegrationError
from core.models import (
    AccountSyncState,
    ConnectedAccount,
    ReplyDraft,
    ReplyPublicationAttempt,
    SocialInteraction,
    SocialPost,
)
from core.tasks import recover_stalled_reply_publications


class InboxStorageTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="inbox-owner",
            email="inbox-owner@example.com",
            password="Strong-Local-Password-1!",
        )
        self.account = ConnectedAccount.objects.create(
            owner=self.owner,
            platform="facebook",
            external_account_id="page-123",
            display_name="Owner Page",
            configured=True,
        )

    def test_duplicate_interactions_update_without_resetting_read_state(self):
        interaction = {
            "id": "comment-123",
            "post_id": "post-123",
            "author": "User",
            "text": "Original",
            "created_at": "2026-12-09T12:00:00+00:00",
        }
        self.assertTrue(
            upsert_interaction(
                self.account,
                interaction,
                interaction_type="comment",
            )
        )
        saved = SocialInteraction.objects.get(account=self.account)
        saved.is_read = True
        saved.analysis_status = "completed"
        saved.analysis_result = {"category": "positive"}
        saved.save(update_fields=["is_read", "analysis_status", "analysis_result"])

        interaction["text"] = "Edited"
        self.assertFalse(
            upsert_interaction(
                self.account,
                interaction,
                interaction_type="comment",
            )
        )
        saved.refresh_from_db()
        self.assertEqual(SocialInteraction.objects.count(), 1)
        self.assertTrue(saved.is_read)
        self.assertEqual(saved.text, "Edited")
        self.assertEqual(saved.analysis_status, "pending")
        self.assertEqual(saved.analysis_result, {})

    def test_meta_webhook_ingestion_is_idempotent_and_account_scoped(self):
        payload = {
            "object": "page",
            "entry": [
                {
                    "id": "page-123",
                    "time": 1796817600,
                    "changes": [
                        {
                            "field": "feed",
                            "value": {
                                "item": "comment",
                                "verb": "add",
                                "comment_id": "comment-123",
                                "post_id": "post-123",
                                "message": "Hello",
                                "from": {"name": "Reader"},
                            },
                        }
                    ],
                }
            ],
        }

        self.assertEqual(process_meta_webhook(payload), 1)
        self.assertEqual(process_meta_webhook(payload), 0)
        interaction = SocialInteraction.objects.get(account=self.account)
        self.assertEqual(interaction.interaction_type, "comment")
        self.assertEqual(interaction.author, "Reader")
        self.assertEqual(interaction.text, "Hello")
        self.assertEqual(interaction.post_id, "post-123")

    def test_instagram_webhook_direct_entry_shape_is_ingested(self):
        instagram_account = ConnectedAccount.objects.create(
            owner=self.owner,
            platform="instagram",
            external_account_id="ig-123",
            display_name="Owner Instagram",
            configured=True,
        )
        payload = {
            "object": "instagram",
            "entry": [
                {
                    "id": "ig-123",
                    "time": 1796817600,
                    "field": "comments",
                    "value": {
                        "id": "ig-comment-123",
                        "from": {"id": "reader-123", "username": "reader"},
                        "text": "Instagram comment",
                        "media": {"id": "ig-post-123"},
                    },
                }
            ],
        }

        self.assertEqual(process_meta_webhook(payload), 1)
        interaction = SocialInteraction.objects.get(account=instagram_account)
        self.assertEqual(interaction.author, "reader")
        self.assertEqual(interaction.post_id, "ig-post-123")
        self.assertEqual(interaction.text, "Instagram comment")

    def test_scheduled_poll_discovers_posts_and_imports_comments_idempotently(self):
        provider = type(
            "FakeProvider",
            (),
            {
                "list_posts_page": lambda self, account, cursor=None: {
                    "results": [
                        {
                            "id": "post-456",
                            "text": "Published post",
                            "media_type": "text",
                            "permalink": "https://example.com/post-456",
                            "created_at": "2026-12-09T12:00:00+00:00",
                        }
                    ],
                    "next_cursor": None,
                },
                "list_comments_page": lambda self, account, post_id, cursor=None: {
                    "results": [
                        {
                            "id": "comment-456",
                            "text": "A new comment",
                            "author": "Reader",
                            "created_at": "2026-12-09T12:00:00+00:00",
                        }
                    ],
                    "next_cursor": None,
                },
            },
        )()
        with patch("social_apps.inbox.services.get_provider", return_value=provider):
            self.assertEqual(sync_account_interactions(self.account), 1)
            self.assertEqual(sync_account_interactions(self.account), 0)

        interaction = SocialInteraction.objects.get(account=self.account)
        self.assertEqual(interaction.post_id, "post-456")
        self.assertEqual(interaction.text, "A new comment")
        self.assertTrue(SocialPost.objects.get(account=self.account).comments_backfill_complete)
        self.assertTrue(AccountSyncState.objects.get(account=self.account).posts_backfill_complete)

    def test_post_and_comment_cursors_advance_until_history_is_complete(self):
        provider = type(
            "FakeProvider",
            (),
            {
                "list_posts_page": Mock(
                    side_effect=[
                        {
                            "results": [
                                {
                                    "id": "post-paged",
                                    "text": "Older post",
                                    "created_at": "2026-12-09T12:00:00+00:00",
                                }
                            ],
                            "next_cursor": "post-page-2",
                        },
                        {"results": [], "next_cursor": None},
                    ]
                ),
                "list_comments_page": Mock(
                    side_effect=[
                        {
                            "results": [
                                {
                                    "id": "comment-new",
                                    "text": "First page",
                                    "created_at": "2026-12-09T12:00:00+00:00",
                                }
                            ],
                            "next_cursor": "comment-page-2",
                        },
                        {
                            "results": [
                                {
                                    "id": "comment-old",
                                    "text": "Second page",
                                    "created_at": "2026-12-08T12:00:00+00:00",
                                }
                            ],
                            "next_cursor": None,
                        },
                    ]
                ),
            },
        )()
        with patch("social_apps.inbox.services.get_provider", return_value=provider):
            sync_account_interactions(self.account)
            sync_account_interactions(self.account)

        self.assertEqual(len(provider.list_posts_page.call_args_list), 2)
        self.assertEqual(
            provider.list_posts_page.call_args_list[0].kwargs["cursor"],
            None,
        )
        self.assertEqual(
            provider.list_posts_page.call_args_list[1].kwargs["cursor"],
            "post-page-2",
        )
        self.assertEqual(
            provider.list_comments_page.call_args_list[1].kwargs["cursor"],
            "comment-page-2",
        )
        self.assertEqual(
            set(SocialInteraction.objects.values_list("external_id", flat=True)),
            {"comment-new", "comment-old"},
        )
        self.assertTrue(AccountSyncState.objects.get(account=self.account).posts_backfill_complete)
        self.assertTrue(SocialPost.objects.get(account=self.account).comments_backfill_complete)


class InboxApiTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="inbox-api-owner",
            email="inbox-api-owner@example.com",
            password="Strong-Local-Password-1!",
        )
        self.account = ConnectedAccount.objects.create(
            owner=self.owner,
            platform="x",
            external_account_id="user-123",
            display_name="Owner X",
            configured=True,
        )
        self.interaction = SocialInteraction.objects.create(
            account=self.account,
            interaction_type="mention",
            external_id="post-456",
            post_id="post-456",
            text="Mention text",
        )
        self.discovered_post = SocialPost.objects.create(
            account=self.account,
            external_id="post-456",
            text="Account post",
            permalink="https://x.com/i/web/status/post-456",
        )
        self.client = APIClient()
        self.client.force_login(self.owner)

    def test_inbox_is_owner_scoped_and_can_mark_read(self):
        other = User.objects.create_user(
            username="other-inbox-owner",
            email="other-inbox-owner@example.com",
            password="Strong-Local-Password-1!",
        )
        other_account = ConnectedAccount.objects.create(
            owner=other,
            platform="x",
            external_account_id="user-999",
            display_name="Other X",
            configured=True,
        )
        other_interaction = SocialInteraction.objects.create(
            account=other_account,
            interaction_type="mention",
            external_id="post-999",
            text="Private mention",
        )

        response = self.client.get("/api/inbox/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], self.interaction.id)

        denied = self.client.post(f"/api/inbox/{other_interaction.id}/read/")
        self.assertEqual(denied.status_code, 404)

    def test_discovered_posts_are_owner_scoped(self):
        response = self.client.get(f"/api/accounts/{self.account.pk}/posts/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"][0]["id"], "post-456")
        self.assertEqual(response.data["count"], 1)
        self.assertIsNone(response.data["next_cursor"])

        invalid_cursor = self.client.get(
            f"/api/accounts/{self.account.pk}/posts/",
            {"cursor": "-1"},
        )
        self.assertEqual(invalid_cursor.status_code, 400)

        other = User.objects.create_user(
            username="other-post-owner",
            email="other-post-owner@example.com",
            password="Strong-Local-Password-1!",
        )
        denied = APIClient()
        denied.force_login(other)
        response = denied.get(f"/api/accounts/{self.account.pk}/posts/")
        self.assertEqual(response.status_code, 404)

        marked = self.client.post(f"/api/inbox/{self.interaction.id}/read/")
        self.assertEqual(marked.status_code, 200)
        self.assertTrue(marked.data["is_read"])
        count = self.client.get("/api/inbox/unread-count/")
        self.assertEqual(count.data["count"], 0)
        marked_unread = self.client.post(
            f"/api/inbox/{self.interaction.id}/read/",
            {"is_read": False},
            format="json",
        )
        self.assertFalse(marked_unread.data["is_read"])
        self.assertEqual(self.client.get("/api/inbox/unread-count/").data["count"], 1)

    def test_manual_sync_only_queues_the_owner_accounts(self):
        other = User.objects.create_user(
            username="other-sync-owner",
            email="other-sync-owner@example.com",
            password="Strong-Local-Password-1!",
        )
        ConnectedAccount.objects.create(
            owner=other,
            platform="x",
            external_account_id="user-999",
            display_name="Other X",
            configured=True,
        )
        with patch(
            "social_apps.inbox.views.sync_social_interactions.apply_async",
            return_value=SimpleNamespace(id="sync-task"),
        ) as apply_async:
            response = self.client.post("/api/inbox/sync/")

        self.assertEqual(response.status_code, 202)
        self.assertEqual(
            apply_async.call_args.kwargs["kwargs"]["account_ids"],
            [self.account.id],
        )

    def test_analysis_status_and_manual_analysis_are_owner_scoped(self):
        other = User.objects.create_user(
            username="other-analysis-owner",
            email="other-analysis-owner@example.com",
            password="Strong-Local-Password-1!",
        )
        ConnectedAccount.objects.create(
            owner=other,
            platform="x",
            external_account_id="user-999",
            display_name="Other X",
        )
        with patch.dict(
            os.environ,
            {
                "AI_COMMENT_ANALYSIS_ENABLED": "true",
                "GEMINI_API_KEY": "test-key",
            },
            clear=False,
        ):
            status = self.client.get("/api/inbox/analysis-status/")
            with patch(
                "social_apps.inbox.views.analyze_pending_interactions.apply_async",
                return_value=SimpleNamespace(id="analysis-task"),
            ) as apply_async:
                queued = self.client.post("/api/inbox/analyze/")

        self.assertTrue(status.data["available"])
        self.assertEqual(queued.status_code, 202)
        self.assertEqual(
            apply_async.call_args.kwargs["kwargs"]["account_ids"],
            [self.account.id],
        )

    def test_reply_workflow_requires_approval_before_platform_publish(self):
        comment = SocialInteraction.objects.create(
            account=self.account,
            interaction_type="comment",
            external_id="comment-123",
            post_id="post-456",
            text="Which language did you use?",
        )
        generated = SimpleNamespace(
            text="Thanks! I used Python.",
            language="English",
            safety_status="safe",
            safety_reason="",
        )
        with patch("social_apps.inbox.views.generate_reply", return_value=(generated, "test-model")):
            response = self.client.post(
                f"/api/inbox/{comment.id}/reply/generate/",
                {"language": "English"},
                format="json",
            )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["status"], "draft")

        provider = SimpleNamespace(reply_to_comment=lambda *args: "reply-789")
        with patch("social_apps.inbox.publishing.get_provider", return_value=provider) as get_provider:
            premature = self.client.post(f"/api/inbox/{comment.id}/reply/publish/")
            self.assertEqual(premature.status_code, 409)
            get_provider.assert_not_called()

            unconfirmed = self.client.post(
                f"/api/inbox/{comment.id}/reply/approve/",
                {"confirm_review": False},
                format="json",
            )
            self.assertEqual(unconfirmed.status_code, 409)

            approved = self.client.post(
                f"/api/inbox/{comment.id}/reply/approve/",
                {"confirm_review": True},
                format="json",
            )
            self.assertEqual(approved.status_code, 200)
            self.assertEqual(approved.data["status"], "approved")

            published = self.client.post(f"/api/inbox/{comment.id}/reply/publish/")
            self.assertEqual(published.status_code, 200)
            self.assertEqual(published.data["status"], "published")
            self.assertEqual(published.data["external_reply_id"], "reply-789")
            get_provider.assert_called_once_with("x")

            duplicate = self.client.post(f"/api/inbox/{comment.id}/reply/publish/")
            self.assertEqual(duplicate.status_code, 409)
            self.assertEqual(get_provider.call_count, 1)

    def test_sensitive_reply_requires_explicit_confirmation(self):
        comment = SocialInteraction.objects.create(
            account=self.account,
            interaction_type="comment",
            external_id="comment-sensitive",
            post_id="post-456",
            text="I have a serious medical concern.",
        )
        generated = SimpleNamespace(
            text="I'm sorry you're dealing with this. Please consult a qualified professional.",
            language="English",
            safety_status="sensitive",
            safety_reason="Medical topic.",
        )
        with patch("social_apps.inbox.views.generate_reply", return_value=(generated, "test-model")):
            created = self.client.post(
                f"/api/inbox/{comment.id}/reply/generate/",
                {},
                format="json",
            )
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.data["safety_status"], "sensitive")

        missing_sensitive_confirmation = self.client.post(
            f"/api/inbox/{comment.id}/reply/approve/",
            {"confirm_review": True, "confirm_sensitive": False},
            format="json",
        )
        self.assertEqual(missing_sensitive_confirmation.status_code, 409)
        self.assertEqual(comment.reply_draft.status, "draft")

        approved = self.client.post(
            f"/api/inbox/{comment.id}/reply/approve/",
            {"confirm_review": True, "confirm_sensitive": True},
            format="json",
        )
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(approved.data["status"], "approved")

    def test_uncertain_reply_publication_requires_verification_before_retry(self):
        comment = SocialInteraction.objects.create(
            account=self.account,
            interaction_type="comment",
            external_id="comment-timeout",
            post_id="post-456",
            text="Is this available?",
        )
        draft = ReplyDraft.objects.create(
            interaction=comment,
            text="Thanks for asking.",
            language="English",
            status="approved",
            safety_status="safe",
        )
        provider = SimpleNamespace(
            reply_to_comment=Mock(
                side_effect=[
                    IntegrationError(
                        "The platform response timed out.",
                        status_code=502,
                        code="provider_timeout",
                    ),
                    "reply-confirmed",
                ]
            )
        )

        with patch("social_apps.inbox.publishing.get_provider", return_value=provider):
            uncertain = self.client.post(f"/api/inbox/{comment.id}/reply/publish/")
            refused = self.client.post(f"/api/inbox/{comment.id}/reply/publish/")
            retried = self.client.post(
                f"/api/inbox/{comment.id}/reply/publish/",
                {"confirm_not_published": True},
                format="json",
            )

        self.assertEqual(uncertain.status_code, 502)
        self.assertEqual(refused.status_code, 409)
        self.assertEqual(refused.data["code"], "reply_outcome_unknown")
        self.assertEqual(retried.status_code, 200)
        self.assertEqual(retried.data["status"], "published")
        self.assertEqual(provider.reply_to_comment.call_count, 2)
        attempts = list(
            ReplyPublicationAttempt.objects.filter(reply_draft=draft).order_by("attempt_number")
        )
        self.assertEqual([attempt.status for attempt in attempts], ["unknown", "succeeded"])

    def test_stalled_reply_publication_is_recovered_as_uncertain(self):
        comment = SocialInteraction.objects.create(
            account=self.account,
            interaction_type="comment",
            external_id="comment-interrupted",
            post_id="post-456",
            text="Question",
        )
        draft = ReplyDraft.objects.create(
            interaction=comment,
            text="Reply",
            language="English",
            status="publishing",
        )
        attempt = ReplyPublicationAttempt.objects.create(
            reply_draft=draft,
            attempt_number=1,
            status="publishing",
        )
        ReplyPublicationAttempt.objects.filter(id=attempt.id).update(
            started_at=timezone.now() - timedelta(minutes=10),
        )

        result = recover_stalled_reply_publications.run()

        self.assertEqual(result["recovered"], 1)
        attempt.refresh_from_db()
        draft.refresh_from_db()
        self.assertEqual(attempt.status, "unknown")
        self.assertFalse(attempt.safe_to_retry)
        self.assertEqual(draft.status, "approved")

    def test_editing_reply_rechecks_safety_before_approval(self):
        comment = SocialInteraction.objects.create(
            account=self.account,
            interaction_type="comment",
            external_id="comment-edited",
            post_id="post-456",
            text="What do you think?",
        )
        generated = SimpleNamespace(
            text="Thanks for asking!",
            language="English",
            safety_status="safe",
            safety_reason="",
        )
        with patch("social_apps.inbox.views.generate_reply", return_value=(generated, "test-model")):
            self.client.post(
                f"/api/inbox/{comment.id}/reply/generate/",
                {},
                format="json",
            )
        reviewed = SimpleNamespace(
            safety_status="sensitive",
            safety_reason="The edited response concerns a financial matter.",
        )
        with patch("social_apps.inbox.views.review_reply_safety", return_value=reviewed):
            edited = self.client.patch(
                f"/api/inbox/{comment.id}/reply/",
                {"text": "Please make this financial decision immediately."},
                format="json",
            )
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(edited.data["safety_status"], "sensitive")
        approval = self.client.post(
            f"/api/inbox/{comment.id}/reply/approve/",
            {"confirm_review": True, "confirm_sensitive": False},
            format="json",
        )
        self.assertEqual(approval.status_code, 409)

    def test_reply_preferences_are_saved_per_owner(self):
        response = self.client.patch(
            "/api/inbox/reply-preferences/",
            {
                "communication_style": "Warm and concise.",
                "business_knowledge": "The project is built with Python and Django.",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["communication_style"], "Warm and concise.")
        self.assertEqual(
            response.data["business_knowledge"],
            "The project is built with Python and Django.",
        )


class MetaWebhookTests(TestCase):
    def test_verification_and_signature_validation(self):
        client = APIClient()
        environment = {
            "META_WEBHOOK_VERIFY_TOKEN": "verify-secret",
            "META_APP_SECRET": "app-secret",
        }
        with patch.dict(os.environ, environment, clear=False):
            verification = client.get(
                "/api/webhooks/meta/",
                {
                    "hub.mode": "subscribe",
                    "hub.verify_token": "verify-secret",
                    "hub.challenge": "challenge-value",
                },
            )
            self.assertEqual(verification.status_code, 200)
            self.assertEqual(verification.content, b"challenge-value")

            body = json.dumps({"object": "page", "entry": []}).encode("utf-8")
            invalid = client.post(
                "/api/webhooks/meta/",
                data=body,
                content_type="application/json",
                HTTP_X_HUB_SIGNATURE_256="sha256=invalid",
            )
            self.assertEqual(invalid.status_code, 403)

            signature = "sha256=" + hmac.new(
                b"app-secret",
                body,
                hashlib.sha256,
            ).hexdigest()
            with patch("core.integrations.webhooks.process_meta_webhook.apply_async") as queue:
                accepted = client.post(
                    "/api/webhooks/meta/",
                    data=body,
                    content_type="application/json",
                    HTTP_X_HUB_SIGNATURE_256=signature,
                )

        self.assertEqual(accepted.status_code, 200)
        queue.assert_called_once()
