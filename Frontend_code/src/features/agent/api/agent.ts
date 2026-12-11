import { api } from "@/shared/api/client";
import type { AgentAction, AgentConversation, AgentRunResult } from "@/shared/types/workspace";

export function getAgentConversations() {
  return api<AgentConversation[]>("/agent/conversations/");
}

export function getAgentControl() {
  return api<{ paused: boolean }>("/agent/control/");
}

export function runAgent(message: string, conversationId: number | null) {
  return api<AgentRunResult>("/agent/run/", {
    method: "POST",
    body: JSON.stringify({ message, ...(conversationId ? { conversation_id: conversationId } : {}) }),
  });
}

export function updateAgentControl(paused: boolean) {
  return api<{ paused: boolean }>("/agent/control/", {
    method: "PATCH",
    body: JSON.stringify({ paused }),
  });
}

export function deleteAgentConversation(conversationId: number) {
  return api(`/agent/conversations/${conversationId}/`, { method: "DELETE" });
}

export function resolveAgentAction(
  actionId: number,
  operation: "confirm" | "cancel",
  confirmNotPublished: boolean,
) {
  return api<AgentAction>(`/agent/actions/${actionId}/${operation}/`, {
    method: "POST",
    body: JSON.stringify({
      confirm: true,
      confirm_not_published: confirmNotPublished,
    }),
  });
}
