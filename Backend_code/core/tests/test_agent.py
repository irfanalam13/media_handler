import os
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

import google.generativeai as genai
from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APITestCase

from core.agent_service import run_agent
from core.agent_tools import (
    AgentToolError,
    execute_agent_tool,
    gemini_tool_definition,
)
from core.models import (
    AgentAction,
    AgentControl,
    AgentConversation,
    ConnectedAccount,
    Content,
    Draft,
    PublishingAttempt,
    ReplyDraft,
    SocialInteraction,
)


class AgentToolTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="agent-owner",
            email="agent-owner@example.com",
            password="Strong-Local-Password-1!",
        )
        self.other_owner = User.objects.create_user(
            username="agent-other-owner",
            email="agent-other-owner@example.com",
            password="Strong-Local-Password-1!",
        )
        self.account = ConnectedAccount.objects.create(
            owner=self.owner,
            platform="instagram",
            external_account_id="agent-ig",
            display_name="Owner Instagram",
            configured=True,
        )
        self.other_account = ConnectedAccount.objects.create(
            owner=self.other_owner,
            platform="facebook",
            external_account_id="other-fb",
            display_name="Other Facebook",
            configured=True,
        )
        self.conversation = AgentConversation.objects.create(
            owner=self.owner,
            title="Review comments",
        )

    def test_comments_and_accounts_are_scoped_to_the_owner(self):
        own_comment = SocialInteraction.objects.create(
            account=self.account,
            interaction_type="comment",
            external_id="own-comment",
            text="How did you build this?",
        )
        SocialInteraction.objects.create(
            account=self.other_account,
            interaction_type="comment",
            external_id="private-comment",
            text="Other owner's private comment.",
        )

        accounts = execute_agent_tool(self.owner, self.conversation, "get_accounts", {})
        comments = execute_agent_tool(
            self.owner,
            self.conversation,
            "get_comments",
            {"account_id": self.account.id, "limit": 10},
        )

        self.assertEqual([account["id"] for account in accounts], [self.account.id])
        self.assertEqual([comment["id"] for comment in comments], [own_comment.id])
        self.assertNotIn("Other owner's private comment.", str(comments))

    def test_paused_agent_refuses_tool_execution(self):
        AgentControl.objects.create(owner=self.owner, paused=True)

        with self.assertRaises(AgentToolError) as raised:
            execute_agent_tool(
                self.owner,
                self.conversation,
                "get_accounts",
                {},
            )

        self.assertEqual(raised.exception.code, "agent_paused")

    def test_create_post_rejects_accounts_owned_by_another_user(self):
        with self.assertRaises(AgentToolError) as raised:
            execute_agent_tool(
                self.owner,
                self.conversation,
                "create_post",
                {
                    "source_text": "A shared idea",
                    "variants": [{"account_id": self.other_account.id, "text": "A caption"}],
                },
            )
        self.assertEqual(raised.exception.code, "account_not_available")
        self.assertFalse(Content.objects.exists())

    def test_create_post_saves_separate_platform_drafts(self):
        facebook = ConnectedAccount.objects.create(
            owner=self.owner,
            platform="facebook",
            external_account_id="agent-fb",
            display_name="Owner Facebook",
            configured=True,
        )

        result = execute_agent_tool(
            self.owner,
            self.conversation,
            "create_post",
            {
                "source_text": "The original idea.",
                "variants": [
                    {"account_id": self.account.id, "text": "An Instagram caption."},
                    {"account_id": facebook.id, "text": "A Facebook version."},
                ],
            },
        )

        self.assertEqual(len(result["drafts"]), 2)
        posts = Draft.objects.filter(content_id=result["content_id"]).order_by("account_id")
        self.assertEqual({post.status for post in posts}, {"draft"})
        self.assertEqual({post.text for post in posts}, {"An Instagram caption.", "A Facebook version."})

    def test_publish_reply_tool_requires_existing_human_approval(self):
        interaction = SocialInteraction.objects.create(
            account=self.account,
            interaction_type="comment",
            external_id="reply-comment",
            text="A comment that needs a reply.",
        )
        reply = ReplyDraft.objects.create(
            interaction=interaction,
            text="A safe reply draft.",
            language="en",
            safety_status="safe",
        )
        with self.assertRaises(AgentToolError) as raised:
            execute_agent_tool(
                self.owner,
                self.conversation,
                "publish_reply",
                {"reply_id": reply.id},
            )
        self.assertEqual(raised.exception.code, "reply_not_approved")

        reply.status = "approved"
        reply.save(update_fields=["status"])
        result = execute_agent_tool(
            self.owner,
            self.conversation,
            "publish_reply",
            {"reply_id": reply.id},
        )
        reply.refresh_from_db()
        self.assertTrue(result["requires_confirmation"])
        self.assertEqual(reply.status, "approved")

    def test_publish_tool_creates_a_confirmation_action_without_publishing(self):
        content = Content.objects.create(owner=self.owner, source_text="A post idea.")
        post = Draft.objects.create(
            owner=self.owner,
            content=content,
            account=self.account,
            text="A reviewed platform caption.",
            status="failed",
        )
        PublishingAttempt.objects.create(
            draft=post,
            attempt_number=1,
            status="unknown",
            safe_to_retry=False,
        )

        result = execute_agent_tool(
            self.owner,
            self.conversation,
            "publish_post",
            {"draft_id": post.id},
        )

        self.assertTrue(result["requires_confirmation"])
        self.assertEqual(AgentAction.objects.get(id=result["action_id"]).status, "pending")
        post.refresh_from_db()
        self.assertEqual(post.status, "failed")

    def test_tool_schema_exposes_all_supported_tools(self):
        tool = gemini_tool_definition(genai)
        self.assertEqual(
            {declaration.name for declaration in tool.function_declarations},
            {
                "get_accounts",
                "get_comments",
                "classify_comment",
                "generate_reply",
                "publish_reply",
                "create_post",
                "publish_post",
                "get_analytics",
                "schedule_post",
            },
        )


class AgentConversationApiTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="agent-api-owner",
            email="agent-api-owner@example.com",
            password="Strong-Local-Password-1!",
        )
        self.account = ConnectedAccount.objects.create(
            owner=self.owner,
            platform="x",
            external_account_id="agent-x",
            display_name="Owner X",
            configured=True,
        )
        self.client.force_authenticate(user=self.owner)

    def test_tool_call_response_is_saved_as_conversation_memory(self):
        conversation = AgentConversation.objects.create(owner=self.owner, title="List accounts")
        function_call = genai.protos.FunctionCall(
            name="get_accounts",
            args={},
        )
        analytics_call = genai.protos.FunctionCall(
            name="get_analytics",
            args={"days": 30},
        )
        function_response = SimpleNamespace(
            parts=[
                genai.protos.Part(function_call=function_call),
                genai.protos.Part(function_call=analytics_call),
            ],
        )
        final_response = SimpleNamespace(
            parts=[genai.protos.Part(text="You have one connected account.")],
            text="You have one connected account.",
        )
        chat = SimpleNamespace(send_message=Mock(side_effect=[function_response, final_response]))
        model = SimpleNamespace(start_chat=lambda history: chat)

        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=False),
            patch("google.generativeai.configure") as configure,
            patch("google.generativeai.GenerativeModel", return_value=model),
        ):
            result = run_agent(conversation, "List my accounts.")

        self.assertEqual(result["response"], "You have one connected account.")
        self.assertEqual(
            [call["name"] for call in result["tool_calls"]],
            ["get_accounts", "get_analytics"],
        )
        self.assertEqual(result["tool_calls"][0]["result"][0]["id"], self.account.id)
        function_parts = chat.send_message.call_args.args[0].parts
        self.assertEqual(
            [part.function_response.name for part in function_parts],
            ["get_accounts", "get_analytics"],
        )
        conversation.refresh_from_db()
        self.assertEqual([item["role"] for item in conversation.messages], ["user", "assistant"])
        self.assertIn("get_accounts", str(conversation.messages[1]["tool_calls"]))
        configure.assert_called_once_with(api_key="test-key")

    def test_unknown_conversation_is_not_accessible(self):
        other_owner = User.objects.create_user(
            username="agent-api-other",
            email="agent-api-other@example.com",
            password="Strong-Local-Password-1!",
        )
        conversation = AgentConversation.objects.create(owner=other_owner, title="Private")

        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=False):
            response = self.client.post(
                "/api/agent/run/",
                {"message": "Continue this.", "conversation_id": conversation.id},
                format="json",
            )

        self.assertEqual(response.status_code, 404)

    def test_conversation_deletion_is_owner_scoped(self):
        conversation = AgentConversation.objects.create(owner=self.owner, title="My private history")
        other_owner = User.objects.create_user(
            username="agent-delete-other",
            email="agent-delete-other@example.com",
            password="Strong-Local-Password-1!",
        )
        private_conversation = AgentConversation.objects.create(
            owner=other_owner,
            title="Another user's history",
        )

        denied = self.client.delete(f"/api/agent/conversations/{private_conversation.id}/")
        deleted = self.client.delete(f"/api/agent/conversations/{conversation.id}/")

        self.assertEqual(denied.status_code, 404)
        self.assertEqual(deleted.status_code, 204)
        self.assertTrue(AgentConversation.objects.filter(id=private_conversation.id).exists())
        self.assertFalse(AgentConversation.objects.filter(id=conversation.id).exists())

    def test_emergency_stop_blocks_agent_runs_and_action_confirmation(self):
        conversation = AgentConversation.objects.create(owner=self.owner, title="Publish")
        action = AgentAction.objects.create(
            owner=self.owner,
            conversation=conversation,
            tool_name="publish_post",
            arguments={"draft_id": 123},
        )
        AgentControl.objects.create(owner=self.owner, paused=True)

        run = self.client.post(
            "/api/agent/run/",
            {"message": "Do something."},
            format="json",
        )
        confirmation = self.client.post(
            f"/api/agent/actions/{action.id}/confirm/",
            {"confirm": True},
            format="json",
        )
        cancelled = self.client.post(
            f"/api/agent/actions/{action.id}/cancel/",
            {"confirm": True},
            format="json",
        )

        self.assertEqual(run.status_code, 409)
        self.assertEqual(run.data["code"], "agent_paused")
        self.assertEqual(confirmation.status_code, 409)
        self.assertEqual(confirmation.data["code"], "agent_paused")
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.data["status"], "cancelled")

    def test_schedule_tool_waits_for_owner_confirmation(self):
        post = Draft.objects.create(
            owner=self.owner,
            account=self.account,
            text="A scheduled post.",
        )
        requested_time = timezone.now() + timedelta(days=2)
        result = execute_agent_tool(
            self.owner,
            AgentConversation.objects.create(owner=self.owner, title="Schedule"),
            "schedule_post",
            {"draft_id": post.id, "scheduled_for": requested_time},
        )

        post.refresh_from_db()
        self.assertTrue(result["requires_confirmation"])
        self.assertEqual(post.status, "draft")

        response = self.client.post(
            f"/api/agent/actions/{result['action_id']}/confirm/",
            {"confirm": True},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        post.refresh_from_db()
        self.assertEqual(post.status, "scheduled")
        self.assertEqual(post.scheduled_for.isoformat(), requested_time.isoformat())

    def test_publishing_uncertain_post_requires_explicit_retry_confirmation(self):
        content = Content.objects.create(owner=self.owner, source_text="Post idea.")
        post = Draft.objects.create(
            owner=self.owner,
            content=content,
            account=self.account,
            text="X post",
            status="failed",
        )
        PublishingAttempt.objects.create(
            draft=post,
            attempt_number=1,
            status="unknown",
            safe_to_retry=False,
        )
        action = AgentAction.objects.create(
            owner=self.owner,
            conversation=AgentConversation.objects.create(owner=self.owner, title="Publish"),
            tool_name="publish_post",
            arguments={"draft_id": post.id},
        )

        with patch("social_apps.publishing.services.publish_one.apply_async") as publish:
            publish.return_value = SimpleNamespace(id="task-123")
            refused = self.client.post(
                f"/api/agent/actions/{action.id}/confirm/",
                {"confirm": True},
                format="json",
            )
            accepted = self.client.post(
                f"/api/agent/actions/{action.id}/confirm/",
                {"confirm": True, "confirm_not_published": True},
                format="json",
            )

        self.assertEqual(refused.status_code, 409)
        self.assertEqual(accepted.status_code, 200)
        self.assertEqual(accepted.data["status"], "completed")
        publish.assert_called_once()
        post.refresh_from_db()
        self.assertEqual(post.status, "publishing")
