import { api } from "@/shared/api/client";
import type { Draft, PublishingFormat } from "@/shared/types/workspace";

type ListResponse<T> = T[] | { results: T[] };

export function getDrafts() {
  return api<ListResponse<Draft>>("/drafts/");
}

export function saveDraft(draftId: number | null, payload: {
  account: number;
  text: string;
  content_format: PublishingFormat;
  media: number[];
}) {
  const path = draftId ? `/drafts/${draftId}/` : "/drafts/";
  return api<Draft>(path, {
    method: draftId ? "PATCH" : "POST",
    body: JSON.stringify(payload),
  });
}

export function scheduleDraft(draftId: number, scheduledFor: string) {
  return api(`/drafts/${draftId}/schedule/`, {
    method: "POST",
    body: JSON.stringify({ scheduled_for: scheduledFor }),
  });
}

export function publishDraft(draftId: number, confirmNotPublished: boolean) {
  return api<{ queued: boolean; detail: string }>(`/drafts/${draftId}/publish/`, {
    method: "POST",
    body: JSON.stringify({ confirm_not_published: confirmNotPublished }),
  });
}
