import { api } from "@/shared/api/client";
import type {
  ContentPublishResult,
  Draft,
  MediaAsset,
  PublishingCapability,
  PublishingFormat,
} from "@/shared/types/workspace";

type ListResponse<T> = T[] | { results: T[] };

export function getMediaAssets() {
  return api<ListResponse<MediaAsset>>("/media/");
}

export function generateCopy(prompt: string, platform?: string) {
  return api<{ available: boolean; draft: string; reason: string }>("/ai/draft/", {
    method: "POST",
    body: JSON.stringify({ prompt, ...(platform ? { platform } : {}) }),
  });
}

export function uploadMedia(form: FormData) {
  return api<MediaAsset>("/media/", { method: "POST", body: form });
}

export function getPublishingCapabilities() {
  return api<PublishingCapability[]>("/publishing/capabilities/");
}

export function createContent(sourceText: string, variants: {
  account: number;
  text: string;
  content_format: PublishingFormat;
  media: number[];
  scheduled_for: string | null;
}[]) {
  return api<{ id: number; platform_posts: Draft[] }>("/contents/", {
    method: "POST",
    body: JSON.stringify({ source_text: sourceText, variants }),
  });
}

export function publishContent(contentId: number, confirmNotPublishedIds: number[] = []) {
  return api<ContentPublishResult>(`/contents/${contentId}/publish/`, {
    method: "POST",
    body: JSON.stringify({ confirm_not_published_ids: confirmNotPublishedIds }),
  });
}
