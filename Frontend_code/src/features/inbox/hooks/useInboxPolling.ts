import { useEffect } from "react";

export function useInboxPolling(enabled: boolean, refresh: () => Promise<void>) {
  useEffect(() => {
    if (!enabled) return;
    const timer = window.setInterval(() => {
      void refresh();
    }, 60_000);
    return () => window.clearInterval(timer);
  }, [enabled, refresh]);
}
