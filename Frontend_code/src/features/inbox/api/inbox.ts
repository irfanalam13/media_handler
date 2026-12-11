import { api } from "@/shared/api/client";
import type {
  AnalysisAvailability,
  InboxPage,
  ReplyDraft,
  ReplyPreferences,
} from "@/shared/types/workspace";

export function getInboxPage(page: number, filter: "all" | "unread") {
  const query = new URLSearchParams({ page: String(page) });
  if (filter === "unread") query.set("unread", "true");
  return api<InboxPage>(`/inbox/?${query.toString()}`);
}

export function getUnreadInteractionCount() {
  return api<{ count: number }>("/inbox/unread-count/");
}

export function getInteractionAnalysisAvailability() {
  return api<AnalysisAvailability>("/inbox/analysis-status/");
}

export function getReplyAssistantAvailability() {
  return api<AnalysisAvailability>("/inbox/reply-status/");
}

export function getReplyPreferences() {
  return api<ReplyPreferences>("/inbox/reply-preferences/");
}

export function syncInbox() {
  return api("/inbox/sync/", { method: "POST" });
}

export function analyzePendingInteractions() {
  return api("/inbox/analyze/", { method: "POST" });
}

export function analyzeInteraction(interactionId: number) {
  return api(`/inbox/${interactionId}/analyze/`, { method: "POST" });
}

export function saveReplyPreferences(preferences: ReplyPreferences) {
  return api<ReplyPreferences>("/inbox/reply-preferences/", {
    method: "PATCH",
    body: JSON.stringify(preferences),
  });
}

export function generateInteractionReply(interactionId: number, language: string) {
  return api<ReplyDraft>(`/inbox/${interactionId}/reply/generate/`, {
    method: "POST",
    body: JSON.stringify({ language }),
  });
}

export function updateInteractionReply(interactionId: number, text: string) {
  return api<ReplyDraft>(`/inbox/${interactionId}/reply/`, {
    method: "PATCH",
    body: JSON.stringify({ text }),
  });
}

export function approveInteractionReply(
  interactionId: number,
  confirmReview: boolean,
  confirmSensitive: boolean,
) {
  return api<ReplyDraft>(`/inbox/${interactionId}/reply/approve/`, {
    method: "POST",
    body: JSON.stringify({
      confirm_review: confirmReview,
      confirm_sensitive: confirmSensitive,
    }),
  });
}

export function publishInteractionReply(interactionId: number, confirmNotPublished: boolean) {
  return api<ReplyDraft>(`/inbox/${interactionId}/reply/publish/`, {
    method: "POST",
    body: JSON.stringify({ confirm_not_published: confirmNotPublished }),
  });
}

export function rejectInteractionReply(interactionId: number) {
  return api<ReplyDraft>(`/inbox/${interactionId}/reply/reject/`, { method: "POST" });
}

export function setInteractionRead(interactionId: number, isRead: boolean) {
  return api(`/inbox/${interactionId}/read/`, {
    method: "POST",
    body: JSON.stringify({ is_read: isRead }),
  });
}

export function markInteractionsRead() {
  return api("/inbox/read-all/", { method: "POST" });
}

