import { api } from "@/shared/api/client";
import type { AnalyticsAdvice, AnalyticsReport } from "@/shared/types/workspace";

export function getAnalyticsReport(days = 30) {
  return api<AnalyticsReport>(`/analytics/report/?days=${days}`);
}

export function syncAnalyticsViews() {
  return api<{ queued: boolean; task_id: string }>("/analytics/sync/", {
    method: "POST",
  });
}

export function getAnalyticsRecommendations(days: number) {
  return api<AnalyticsAdvice>("/analytics/recommendations/", {
    method: "POST",
    body: JSON.stringify({ days }),
  });
}
