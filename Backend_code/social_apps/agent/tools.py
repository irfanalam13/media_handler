
from django.db import transaction
from django.utils import timezone
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator
from rest_framework import status

from core.models import (
    AgentAction,
    AgentControl,
    ConnectedAccount,
    Content,
    Draft,
    ReplyDraft,
    ReplyPreferences,
    SocialInteraction,
)
from social_apps.analytics.services import build_analytics_report
from social_apps.inbox.analysis import (
    CommentAnalysisError,
    analysis_configuration,
    classify_interaction,
)
from social_apps.inbox.publishing import ReplyPublishingError, publish_approved_reply
from social_apps.inbox.replies import ReplyAssistantError, generate_reply
from social_apps.publishing.services import queue_draft_publication


class AgentToolError(Exception):
    def __init__(self, message, *, code="agent_tool_error", status_code=400):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class ToolArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GetAccountsArguments(ToolArguments):
    pass


class GetCommentsArguments(ToolArguments):
    account_id: int | None = Field(default=None, description="Only read comments for this account.")
    limit: int = Field(default=10, ge=1, le=25, description="Maximum number of recent comments.")


class ClassifyCommentArguments(ToolArguments):
    comment_id: int = Field(gt=0, description="The local comment ID returned by get_comments.")


class GenerateReplyArguments(ToolArguments):
    comment_id: int = Field(gt=0, description="The local comment ID returned by get_comments.")
    language: str = Field(default="auto", min_length=2, max_length=80)


class PublishReplyArguments(ToolArguments):
    reply_id: int = Field(gt=0, description="The local reply draft ID.")


class PostVariant(ToolArguments):
    account_id: int = Field(gt=0, description="A connected account ID returned by get_accounts.")
    text: str = Field(min_length=1, max_length=10000, description="Reviewed platform-specific post copy.")

    @field_validator("text")
    @classmethod
    def validate_text(cls, value):
        if not value.strip():
            raise ValueError("Post text cannot be blank.")
        return value.strip()


class CreatePostArguments(ToolArguments):
    source_text: str = Field(min_length=1, max_length=10000)
    variants: list[PostVariant] = Field(min_length=1, max_length=10)

    @field_validator("source_text")
    @classmethod
    def validate_source_text(cls, value):
        if not value.strip():
            raise ValueError("Source text cannot be blank.")
        return value.strip()

    @model_validator(mode="after")
    def validate_unique_accounts(self):
        account_ids = [variant.account_id for variant in self.variants]
        if len(account_ids) != len(set(account_ids)):
            raise ValueError("Use each connected account only once.")
        return self


class PublishPostArguments(ToolArguments):
    draft_id: int = Field(gt=0, description="A local platform post ID returned by create_post.")


class GetAnalyticsArguments(ToolArguments):
    account_id: int | None = Field(default=None)
    days: int = Field(default=30, ge=7, le=365)


class SchedulePostArguments(ToolArguments):
    draft_id: int = Field(gt=0)
    scheduled_for: AwareDatetime = Field(description="Future publication time with a timezone.")


TOOL_MODELS: dict[str, type[ToolArguments]] = {
    "get_accounts": GetAccountsArguments,
    "get_comments": GetCommentsArguments,
    "classify_comment": ClassifyCommentArguments,
    "generate_reply": GenerateReplyArguments,
    "publish_reply": PublishReplyArguments,
    "create_post": CreatePostArguments,
    "publish_post": PublishPostArguments,
    "get_analytics": GetAnalyticsArguments,
    "schedule_post": SchedulePostArguments,
}

TOOL_DESCRIPTIONS = {
    "get_accounts": "List this user's connected social accounts and their authorization status.",
    "get_comments": "Read recent comments already collected in this user's inbox. Does not fetch outside the app.",
    "classify_comment": "Classify one owned inbox comment and save its structured priority and category.",
    "generate_reply": "Generate and safety-review a reply draft for an owned comment. Never publishes.",
    "publish_reply": "Request human confirmation to publish an already approved reply draft.",
    "create_post": "Create a shared content item with a separate caption for each owned connected account. Creates drafts only.",
    "publish_post": "Request human confirmation to publish one owned platform-specific post.",
    "get_analytics": "Review available account-level metrics and trends for this user's accounts. Do not infer per-post performance.",
    "schedule_post": "Request human confirmation to schedule one owned draft for a future time.",
}


def _gemini_schema(schema, definitions):
    if "$ref" in schema:
        return _gemini_schema(definitions[schema["$ref"].split("/")[-1]], definitions)
    alternatives = schema.get("anyOf")
    if alternatives:
        schema = next(
            (item for item in alternatives if item.get("type") != "null"),
            alternatives[0],
        )
    type_name = schema.get("type", "object")
    result = {
        "type": {
            "object": "OBJECT",
            "array": "ARRAY",
            "string": "STRING",
            "integer": "INTEGER",
            "number": "NUMBER",
            "boolean": "BOOLEAN",
        }.get(type_name, "OBJECT"),
    }
    if "description" in schema:
        result["description"] = schema["description"]
    if "enum" in schema:
        result["enum"] = schema["enum"]
    if "properties" in schema:
        result["properties"] = {
            key: _gemini_schema(value, definitions)
            for key, value in schema["properties"].items()
        }
    if "items" in schema:
        result["items"] = _gemini_schema(schema["items"], definitions)
    if "required" in schema:
        result["required"] = schema["required"]
    return result


def gemini_tool_definition(genai):
    declarations = []
    for name, argument_model in TOOL_MODELS.items():
        schema = argument_model.model_json_schema()
        declarations.append(
            genai.protos.FunctionDeclaration(
                name=name,
                description=TOOL_DESCRIPTIONS[name],
                parameters=_gemini_schema(schema, schema.get("$defs", {})),
            )
        )
    return genai.protos.Tool(function_declarations=declarations)


def _owned_interaction(owner, comment_id):
    try:
        return SocialInteraction.objects.select_related("account").get(
            id=comment_id,
            account__owner=owner,
            interaction_type="comment",
        )
    except SocialInteraction.DoesNotExist as exc:
        raise AgentToolError("Comment not found.", code="comment_not_found", status_code=404) from exc


def _create_pending_action(owner, conversation, tool_name, arguments):
    action = AgentAction.objects.create(
        owner=owner,
        conversation=conversation,
        tool_name=tool_name,
        arguments=arguments.model_dump(mode="json"),
    )
    return {
        "requires_confirmation": True,
        "action_id": action.id,
        "tool": tool_name,
        "detail": "This action is waiting for your explicit confirmation.",
    }


def execute_agent_tool(owner, conversation, tool_name, raw_arguments):
    if AgentControl.objects.filter(owner=owner, paused=True).exists():
        raise AgentToolError(
            "The agent is paused. Resume it in the emergency-stop control before running tools.",
            code="agent_paused",
            status_code=409,
        )
    argument_model = TOOL_MODELS.get(tool_name)
    if argument_model is None:
        raise AgentToolError("Unknown agent tool.", code="unknown_tool")
    arguments = argument_model.model_validate(raw_arguments)

    if tool_name == "get_accounts":
        return list(
            ConnectedAccount.objects.filter(owner=owner)
            .order_by("platform", "id")
            .values("id", "platform", "display_name", "configured")
        )

    if tool_name == "get_comments":
        comments = SocialInteraction.objects.filter(
            account__owner=owner,
            interaction_type="comment",
        ).select_related("account")
        if arguments.account_id is not None:
            comments = comments.filter(account_id=arguments.account_id)
        return [
            {
                "id": item.id,
                "account_id": item.account_id,
                "account_name": item.account.display_name,
                "platform": item.account.platform,
                "author": item.author,
                "text": item.text[:2000],
                "occurred_at": item.occurred_at.isoformat() if item.occurred_at else None,
                "analysis": item.analysis_result if item.analysis_status == "completed" else None,
            }
            for item in comments.order_by("-created_at", "-id")[:arguments.limit]
        ]

    if tool_name == "classify_comment":
        interaction = _owned_interaction(owner, arguments.comment_id)
        available, reason = analysis_configuration()
        if not available:
            raise AgentToolError(reason, code="analysis_not_configured", status_code=409)
        analysis_started_at = timezone.now()
        try:
            result, model_name = classify_interaction(
                interaction.text,
                platform=interaction.account.platform,
            )
        except CommentAnalysisError as exc:
            interaction.analysis_status = "failed"
            interaction.analysis_result = {}
            interaction.analysis_model = ""
            interaction.analysis_error_code = exc.code
            interaction.analysis_started_at = analysis_started_at
            interaction.analyzed_at = timezone.now()
            interaction.save(
                update_fields=[
                    "analysis_status",
                    "analysis_result",
                    "analysis_model",
                    "analysis_error_code",
                    "analysis_started_at",
                    "analyzed_at",
                    "updated_at",
                ]
            )
            raise AgentToolError(str(exc), code=exc.code, status_code=503) from exc
        interaction.analysis_status = "completed"
        interaction.analysis_result = result.model_dump(mode="json")
        interaction.analysis_model = model_name
        interaction.analysis_error_code = ""
        interaction.analysis_started_at = analysis_started_at
        interaction.analyzed_at = timezone.now()
        interaction.save(
            update_fields=[
                "analysis_status",
                "analysis_result",
                "analysis_model",
                "analysis_error_code",
                "analysis_started_at",
                "analyzed_at",
                "updated_at",
            ]
        )
        return {"comment_id": interaction.id, **interaction.analysis_result}

    if tool_name == "generate_reply":
        interaction = _owned_interaction(owner, arguments.comment_id)
        if hasattr(interaction, "reply_draft") and interaction.reply_draft.status in {
            "approved",
            "publishing",
            "published",
        }:
            raise AgentToolError(
                "An approved or published reply cannot be replaced.",
                code="reply_not_editable",
                status_code=409,
            )
        preferences, _ = ReplyPreferences.objects.get_or_create(owner=owner)
        try:
            generated, model_name = generate_reply(
                interaction,
                preferences,
                language=arguments.language,
            )
        except ReplyAssistantError as exc:
            raise AgentToolError(str(exc), code=exc.code, status_code=exc.status_code) from exc
        reply, _ = ReplyDraft.objects.update_or_create(
            interaction=interaction,
            defaults={
                "text": generated.text,
                "language": generated.language,
                "status": "draft",
                "safety_status": generated.safety_status,
                "safety_reason": generated.safety_reason,
                "external_reply_id": "",
                "approved_at": None,
                "published_at": None,
            },
        )
        return {
            "reply_id": reply.id,
            "comment_id": interaction.id,
            "text": reply.text,
            "language": reply.language,
            "safety_status": reply.safety_status,
            "safety_reason": reply.safety_reason,
            "status": reply.status,
            "model": model_name,
            "detail": "Review this draft and approve it in the inbox before requesting publication.",
        }

    if tool_name == "publish_reply":
        try:
            reply = ReplyDraft.objects.select_related("interaction__account").get(
                id=arguments.reply_id,
                interaction__account__owner=owner,
            )
        except ReplyDraft.DoesNotExist as exc:
            raise AgentToolError(
                "Reply draft not found.",
                code="reply_not_found",
                status_code=404,
            ) from exc
        if reply.status != "approved":
            raise AgentToolError(
                "Approve the reply in the inbox before requesting publication.",
                code="reply_not_approved",
                status_code=409,
            )
        return _create_pending_action(owner, conversation, tool_name, arguments)

    if tool_name == "create_post":
        account_ids = [variant.account_id for variant in arguments.variants]
        owned_accounts = {
            account.id: account
            for account in ConnectedAccount.objects.filter(
                owner=owner,
                configured=True,
                id__in=account_ids,
            )
        }
        if len(owned_accounts) != len(account_ids):
            raise AgentToolError(
                "Every variant must use one of your authorized accounts.",
                code="account_not_available",
                status_code=404,
            )
        with transaction.atomic():
            content = Content.objects.create(owner=owner, source_text=arguments.source_text)
            posts = [
                Draft.objects.create(
                    owner=owner,
                    content=content,
                    account=owned_accounts[variant.account_id],
                    text=variant.text,
                )
                for variant in arguments.variants
            ]
        return {
            "content_id": content.id,
            "drafts": [
                {
                    "draft_id": post.id,
                    "account_id": post.account_id,
                    "platform": post.account.platform,
                    "text": post.text,
                    "status": post.status,
                }
                for post in posts
            ],
            "detail": "Created platform-specific drafts only; nothing was published or scheduled.",
        }

    if tool_name == "publish_post":
        try:
            post = Draft.objects.select_related("account").get(
                id=arguments.draft_id,
                owner=owner,
            )
        except Draft.DoesNotExist as exc:
            raise AgentToolError("Post draft not found.", code="draft_not_found", status_code=404) from exc
        if post.status in {"published", "publishing"}:
            raise AgentToolError(
                f"This post is already {post.status}.",
                code="draft_not_publishable",
                status_code=409,
            )
        if not post.account.configured:
            raise AgentToolError(
                "Authorize this account before publishing its post.",
                code="not_connected",
                status_code=409,
            )
        return _create_pending_action(owner, conversation, tool_name, arguments)

    if tool_name == "get_analytics":
        report = build_analytics_report(owner, days=arguments.days)
        if arguments.account_id is not None:
            report["accounts"] = [
                account
                for account in report["accounts"]
                if account["account_id"] == arguments.account_id
            ]
            account_ids = {account["account_id"] for account in report["accounts"]}
            report["evidence"] = {
                key: value
                for key, value in report["evidence"].items()
                if value.get("account_id") in account_ids
            }
            report["comparisons"] = {
                metric: [
                    item
                    for item in values
                    if item["account_id"] in account_ids
                ]
                for metric, values in report["comparisons"].items()
            }
        return report

    if tool_name == "schedule_post":
        try:
            post = Draft.objects.select_related("account").get(
                id=arguments.draft_id,
                owner=owner,
            )
        except Draft.DoesNotExist as exc:
            raise AgentToolError("Post draft not found.", code="draft_not_found", status_code=404) from exc
        if post.status in {"published", "publishing"}:
            raise AgentToolError(
                f"A {post.status} post cannot be scheduled.",
                code="draft_not_schedulable",
                status_code=409,
            )
        if not post.account.configured:
            raise AgentToolError(
                "Authorize this account before scheduling its post.",
                code="not_connected",
                status_code=409,
            )
        if arguments.scheduled_for <= timezone.now():
            raise AgentToolError(
                "The schedule time must be in the future.",
                code="invalid_schedule",
            )
        latest = post.publishing_attempts.order_by("-attempt_number").first()
        if latest and not latest.safe_to_retry:
            raise AgentToolError(
                "Verify that the previous publication did not succeed before scheduling this post.",
                code="publication_outcome_unknown",
                status_code=409,
            )
        return _create_pending_action(owner, conversation, tool_name, arguments)

    raise AgentToolError("Unknown agent tool.", code="unknown_tool")


def confirm_agent_action(action, *, confirm_not_published=False):
    if AgentControl.objects.filter(owner=action.owner, paused=True).exists():
        raise AgentToolError(
            "The agent is paused. Resume it before confirming agent actions.",
            code="agent_paused",
            status_code=409,
        )
    if action.tool_name == "publish_reply":
        try:
            reply = publish_approved_reply(
                action.arguments["reply_id"],
                action.owner,
                confirm_not_published=confirm_not_published,
            )
        except ReplyPublishingError as exc:
            raise AgentToolError(
                str(exc),
                code=exc.code,
                status_code=exc.status_code,
            ) from exc
        return {
            "reply_id": reply.id,
            "status": reply.status,
            "external_reply_id": reply.external_reply_id,
        }

    if action.tool_name == "publish_post":
        try:
            post = Draft.objects.select_for_update().select_related("account").get(
                id=action.arguments["draft_id"],
                owner=action.owner,
            )
        except Draft.DoesNotExist as exc:
            raise AgentToolError("Post draft not found.", code="draft_not_found", status_code=404) from exc
        if not post.account.configured:
            raise AgentToolError(
                "Authorize this account before publishing its post.",
                code="not_connected",
                status_code=409,
            )
        result, response_status = queue_draft_publication(
            post,
            confirm_not_published=confirm_not_published,
        )
        if response_status >= status.HTTP_400_BAD_REQUEST:
            raise AgentToolError(
                result["detail"],
                code=result.get("code", "publish_failed"),
                status_code=response_status,
            )
        return result

    if action.tool_name == "schedule_post":
        arguments = SchedulePostArguments.model_validate(action.arguments)
        try:
            post = Draft.objects.select_for_update().select_related("account").get(
                id=arguments.draft_id,
                owner=action.owner,
            )
        except Draft.DoesNotExist as exc:
            raise AgentToolError("Post draft not found.", code="draft_not_found", status_code=404) from exc
        if not post.account.configured:
            raise AgentToolError(
                "Authorize this account before scheduling its post.",
                code="not_connected",
                status_code=409,
            )
        if post.status in {"published", "publishing"}:
            raise AgentToolError(
                f"A {post.status} post cannot be scheduled.",
                code="draft_not_schedulable",
                status_code=409,
            )
        if arguments.scheduled_for <= timezone.now():
            raise AgentToolError(
                "The schedule time must still be in the future.",
                code="invalid_schedule",
            )
        latest = post.publishing_attempts.order_by("-attempt_number").first()
        if latest and not latest.safe_to_retry:
            raise AgentToolError(
                "Verify that the previous publication did not succeed before scheduling this post.",
                code="publication_outcome_unknown",
                status_code=409,
            )
        post.status = "scheduled"
        post.scheduled_for = arguments.scheduled_for
        post.save(update_fields=["status", "scheduled_for"])
        return {
            "draft_id": post.id,
            "status": post.status,
            "scheduled_for": post.scheduled_for.isoformat(),
        }

    raise AgentToolError("This agent action cannot be confirmed.", code="unknown_action")


def serialize_agent_action(action):
    requires_not_published_confirmation = False
    summary = {}
    if action.tool_name == "publish_post":
        post = Draft.objects.filter(id=action.arguments.get("draft_id"), owner=action.owner).first()
        if post:
            summary = {
                "account_name": post.account.display_name,
                "platform": post.account.platform,
                "text": post.text,
            }
            latest = post.publishing_attempts.order_by("-attempt_number").first()
            requires_not_published_confirmation = post.status == "failed" and (
                latest is None or not latest.safe_to_retry
            )
    elif action.tool_name == "publish_reply":
        reply = ReplyDraft.objects.filter(
            id=action.arguments.get("reply_id"),
            interaction__account__owner=action.owner,
        ).select_related("interaction__account").first()
        if reply:
            summary = {
                "account_name": reply.interaction.account.display_name,
                "platform": reply.interaction.account.platform,
                "text": reply.text,
                "comment": reply.interaction.text,
            }
            latest = reply.publication_attempts.order_by("-attempt_number").first()
            requires_not_published_confirmation = bool(
                latest and not latest.safe_to_retry and latest.status != "succeeded"
            )
    elif action.tool_name == "schedule_post":
        post = Draft.objects.filter(
            id=action.arguments.get("draft_id"),
            owner=action.owner,
        ).select_related("account").first()
        if post:
            summary = {
                "account_name": post.account.display_name,
                "platform": post.account.platform,
                "text": post.text,
            }
    return {
        "id": action.id,
        "tool_name": action.tool_name,
        "arguments": action.arguments,
        "summary": summary,
        "status": action.status,
        "result": action.result,
        "requires_not_published_confirmation": requires_not_published_confirmation,
        "created_at": action.created_at.isoformat(),
    }
