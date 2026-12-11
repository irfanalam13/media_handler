import { useEffect } from "react";
import type { Draft } from "@/shared/types/workspace";

export function usePublishingStatusRefresh(drafts: Draft[], refresh: () => Promise<void>) {
  useEffect(() => {
    if (!drafts.some((draft) => draft.status === "publishing")) return;
    const timer = window.setInterval(() => {
      void refresh();
    }, 3_000);
    return () => window.clearInterval(timer);
  }, [drafts, refresh]);
}
