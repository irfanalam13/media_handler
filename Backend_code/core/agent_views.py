import logging
import os
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .agent_service import AgentServiceError, run_agent
from .agent_tools import AgentToolError, confirm_agent_action, serialize_agent_action
from .models import AgentAction, AgentControl, AgentConversation
from .serializers import AgentControlSerializer
from .throttling import AgentRateThrottle, PublicationRateThrottle

logger = logging.getLogger(__name__)


class AgentRunRequestSerializer(serializers.Serializer):
    message = serializers.CharField(min_length=1, max_length=2000, trim_whitespace=True)
    conversation_id = serializers.IntegerField(min_value=1, required=False)


class AgentActionConfirmationSerializer(serializers.Serializer):
    confirm = serializers.BooleanField()
    confirm_not_published = serializers.BooleanField(required=False, default=False)


class AgentConversationListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        conversations = (
            AgentConversation.objects.filter(owner=request.user)
            .prefetch_related("actions")
            .order_by("-updated_at", "-id")[:10]
        )
        return Response([serialize_conversation(item) for item in conversations])


class AgentControlView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        control, _ = AgentControl.objects.get_or_create(owner=request.user)
        return Response({"paused": control.paused, "updated_at": control.updated_at})

    def patch(self, request):
        serializer = AgentControlSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        control, _ = AgentControl.objects.get_or_create(owner=request.user)
        paused = serializer.validated_data["paused"]
        if control.paused != paused:
            control.paused = paused
            control.save(update_fields=["paused", "updated_at"])
            logger.warning(
                "agent_control_changed owner_id=%s paused=%s",
                request.user.pk,
                paused,
            )
        return Response({"paused": control.paused, "updated_at": control.updated_at})


class AgentConversationDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        try:
            conversation = AgentConversation.objects.get(id=pk, owner=request.user)
        except AgentConversation.DoesNotExist:
            return Response(
                {"detail": "Conversation not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        conversation.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class AgentRunView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [AgentRateThrottle]

    def post(self, request):
        if AgentControl.objects.filter(owner=request.user, paused=True).exists():
            return Response(
                {"detail": "The agent is paused.", "code": "agent_paused"},
                status=status.HTTP_409_CONFLICT,
            )
        serializer = AgentRunRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not os.getenv("GEMINI_API_KEY", "").strip():
            return Response(
                {"detail": "GEMINI_API_KEY is not configured.", "code": "agent_not_configured"},
                status=status.HTTP_409_CONFLICT,
            )

        with transaction.atomic():
            conversation_id = serializer.validated_data.get("conversation_id")
            if conversation_id is None:
                conversation = AgentConversation.objects.create(
                    owner=request.user,
                    title=serializer.validated_data["message"][:120],
                )
            else:
                try:
                    conversation = (
                        AgentConversation.objects.select_for_update()
                        .get(id=conversation_id, owner=request.user)
                    )
                except AgentConversation.DoesNotExist:
                    return Response(
                        {"detail": "Conversation not found."},
                        status=status.HTTP_404_NOT_FOUND,
                    )
                if (
                    conversation.is_running
                    and conversation.run_started_at
                    and conversation.run_started_at > timezone.now() - timedelta(minutes=10)
                ):
                    return Response(
                        {"detail": "This conversation is already processing a request."},
                        status=status.HTTP_409_CONFLICT,
                    )
            conversation.is_running = True
            conversation.run_started_at = timezone.now()
            conversation.save(update_fields=["is_running", "run_started_at", "updated_at"])

        try:
            result = run_agent(conversation, serializer.validated_data["message"])
        except AgentServiceError as exc:
            return Response(
                {"detail": str(exc), "code": exc.code},
                status=exc.status_code,
            )
        finally:
            AgentConversation.objects.filter(id=conversation.id, owner=request.user).update(
                is_running=False,
                run_started_at=None,
            )
        conversation.refresh_from_db()
        return Response(
            {
                "conversation_id": conversation.id,
                "response": result["response"],
                "tool_calls": result["tool_calls"],
                "messages": conversation.messages,
                "actions": [
                    serialize_agent_action(action)
                    for action in conversation.actions.order_by("created_at", "id")
                ],
            }
        )


class AgentActionView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [PublicationRateThrottle]

    def post(self, request, pk, operation):
        serializer = AgentActionConfirmationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not serializer.validated_data["confirm"]:
            return Response(
                {"detail": "Confirm the action or cancel it using the cancel operation."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            try:
                action = AgentAction.objects.select_for_update().get(
                    id=pk,
                    owner=request.user,
                )
            except AgentAction.DoesNotExist:
                return Response(
                    {"detail": "Agent action not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )
            if action.status != "pending":
                return Response(
                    {"detail": f"This action is already {action.status}."},
                    status=status.HTTP_409_CONFLICT,
                )

            if operation == "confirm":
                try:
                    result = confirm_agent_action(
                        action,
                        confirm_not_published=serializer.validated_data["confirm_not_published"],
                    )
                except AgentToolError as exc:
                    return Response(
                        {"detail": str(exc), "code": exc.code},
                        status=exc.status_code,
                    )
                action.status = "completed"
                action.result = result
            else:
                action.status = "cancelled"
                action.result = {"detail": "The user cancelled this action."}
            action.save(update_fields=["status", "result", "updated_at"])
            logger.info(
                "agent_action_resolved owner_id=%s action_id=%s tool=%s status=%s",
                request.user.pk,
                action.pk,
                action.tool_name,
                action.status,
            )

        return Response(serialize_agent_action(action))


def serialize_conversation(conversation):
    return {
        "id": conversation.id,
        "title": conversation.title,
        "messages": conversation.messages,
        "is_running": conversation.is_running,
        "created_at": conversation.created_at.isoformat(),
        "updated_at": conversation.updated_at.isoformat(),
        "actions": [
            serialize_agent_action(action)
            for action in conversation.actions.order_by("created_at", "id")
        ],
    }
