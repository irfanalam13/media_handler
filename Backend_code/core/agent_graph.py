import logging
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph
from pydantic import ValidationError

from .agent_tools import AgentToolError, execute_agent_tool
from .models import AgentConversation

logger = logging.getLogger(__name__)

MAX_TOOL_CALLS = 8
MAX_TOOL_ROUNDS = 10

TOOL_SPECIALISTS = {
    "get_accounts": "monitoring_agent",
    "get_comments": "monitoring_agent",
    "classify_comment": "monitoring_agent",
    "generate_reply": "reply_agent",
    "publish_reply": "reply_agent",
    "create_post": "publishing_agent",
    "publish_post": "publishing_agent",
    "schedule_post": "publishing_agent",
    "get_analytics": "analytics_agent",
}


class AgentGraphState(TypedDict, total=False):
    owner: Any
    conversation: AgentConversation
    chat: Any
    response: Any
    pending_calls: list[Any]
    function_responses: list[Any]
    tool_calls: list[dict[str, Any]]
    call_count: int
    round_count: int
    answer: str
    genai: Any


def _function_call_parts(response):
    return [
        part.function_call
        for part in response.parts
        if getattr(part.function_call, "name", "")
    ]


def orchestrator_agent(state: AgentGraphState):
    round_count = state.get("round_count", 0) + 1
    if round_count > MAX_TOOL_ROUNDS:
        return {
            "answer": "I stopped after reaching the workflow tool-call limit. Review completed actions before continuing.",
            "pending_calls": [],
            "round_count": round_count,
        }

    calls = _function_call_parts(state["response"])
    if not calls:
        return {
            "answer": getattr(state["response"], "text", "").strip(),
            "pending_calls": [],
            "round_count": round_count,
        }
    return {"pending_calls": calls, "round_count": round_count}


def _route_to_specialist(state: AgentGraphState):
    if state.get("answer") is not None:
        return END
    calls = state.get("pending_calls", [])
    if not calls:
        return "tool_feedback"
    return TOOL_SPECIALISTS.get(calls[0].name, "monitoring_agent")


def _execute_specialist(state: AgentGraphState):
    function_call = state["pending_calls"][0]
    name = function_call.name
    arguments = _function_arguments(function_call.args)
    call_count = state.get("call_count", 0)
    error_code = ""

    if call_count >= MAX_TOOL_CALLS:
        result = {
            "error": "The tool-call limit was reached. Summarize the available results.",
            "code": "tool_call_limit",
        }
        error_code = "tool_call_limit"
    else:
        try:
            result = execute_agent_tool(
                state["owner"],
                state["conversation"],
                name,
                arguments,
            )
        except AgentToolError as exc:
            result = {"error": str(exc), "code": exc.code}
            error_code = exc.code
        except ValidationError:
            result = {
                "error": "The tool arguments were invalid.",
                "code": "invalid_arguments",
            }
            error_code = "invalid_arguments"

    logger.info(
        "agent_tool_call owner_id=%s conversation_id=%s tool=%s outcome=%s error_code=%s",
        state["owner"].pk,
        state["conversation"].pk,
        name,
        "failed" if error_code else "completed",
        error_code or "-",
    )
    tool_call = {"name": name, "arguments": arguments, "result": result}
    function_responses = [
        *state.get("function_responses", []),
        state["genai"].protos.Part(
            function_response=state["genai"].protos.FunctionResponse(
                name=name,
                response={"result": result},
            )
        ),
    ]
    return {
        "pending_calls": state["pending_calls"][1:],
        "function_responses": function_responses,
        "tool_calls": [*state.get("tool_calls", []), tool_call],
        "call_count": call_count + 1,
    }


def _monitoring_agent(state: AgentGraphState):
    return _execute_specialist(state)


def _reply_agent(state: AgentGraphState):
    return _execute_specialist(state)


def _publishing_agent(state: AgentGraphState):
    return _execute_specialist(state)


def _analytics_agent(state: AgentGraphState):
    return _execute_specialist(state)


def _route_after_specialist(state: AgentGraphState):
    if state.get("pending_calls"):
        return _route_to_specialist(state)
    return "tool_feedback"


def _send_tool_feedback(state: AgentGraphState):
    response = state["chat"].send_message(
        state["genai"].protos.Content(
            parts=state["function_responses"]
        ),
        request_options={"timeout": 45},
    )
    return {"response": response, "function_responses": []}


def _build_graph():
    graph = StateGraph(AgentGraphState)
    graph.add_node("orchestrator_agent", orchestrator_agent)
    graph.add_node("monitoring_agent", _monitoring_agent)
    graph.add_node("reply_agent", _reply_agent)
    graph.add_node("publishing_agent", _publishing_agent)
    graph.add_node("analytics_agent", _analytics_agent)
    graph.add_node("tool_feedback", _send_tool_feedback)
    graph.set_entry_point("orchestrator_agent")
    graph.add_conditional_edges(
        "orchestrator_agent",
        _route_to_specialist,
        {
            END: END,
            "monitoring_agent": "monitoring_agent",
            "reply_agent": "reply_agent",
            "publishing_agent": "publishing_agent",
            "analytics_agent": "analytics_agent",
            "tool_feedback": "tool_feedback",
        },
    )
    for specialist in (
        "monitoring_agent",
        "reply_agent",
        "publishing_agent",
        "analytics_agent",
    ):
        graph.add_conditional_edges(
            specialist,
            _route_after_specialist,
            {
                "monitoring_agent": "monitoring_agent",
                "reply_agent": "reply_agent",
                "publishing_agent": "publishing_agent",
                "analytics_agent": "analytics_agent",
                "tool_feedback": "tool_feedback",
            },
        )
    graph.add_edge("tool_feedback", "orchestrator_agent")
    return graph.compile()


AGENT_GRAPH = _build_graph()


def _function_arguments(value):
    if hasattr(value, "items"):
        return {key: _function_arguments(item) for key, item in value.items()}
    if not isinstance(value, (str, bytes)) and hasattr(value, "__iter__"):
        return [_function_arguments(item) for item in value]
    return value
