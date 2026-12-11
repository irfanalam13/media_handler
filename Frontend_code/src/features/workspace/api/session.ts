import { api } from "@/shared/api/client";
import type { ProviderStatus } from "@/shared/types/workspace";

export function getCurrentUser() {
  return api<{ id: number; email: string }>("/auth/me/");
}

export function signIn(email: string, password: string) {
  return api("/auth/login/", { method: "POST", body: JSON.stringify({ email, password }) });
}

export function signOut() {
  return api("/auth/logout/", { method: "POST" });
}

export function getProviderStatuses() {
  return api<ProviderStatus[]>("/integrations/providers/");
}
