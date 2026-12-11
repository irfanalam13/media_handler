import { api } from "@/shared/api/client";
import type {
  Account,
  AccountPostSync,
  DiscoveredPost,
  SocialComment,
} from "@/shared/types/workspace";

type ListResponse<T> = T[] | { results: T[] };

export function getAccounts() {
  return api<ListResponse<Account>>("/accounts/");
}

export function disconnectAccount(accountId: number) {
  return api(`/accounts/${accountId}/disconnect/`, { method: "POST" });
}

export function subscribeAccountWebhook(accountId: number) {
  return api(`/accounts/${accountId}/subscribe-webhook/`, { method: "POST" });
}

export function getAccountComments(accountId: number, postId: string, cursor?: string) {
  const query = new URLSearchParams();
  if (postId) query.set("post_id", postId);
  if (cursor) query.set("cursor", cursor);
  const queryString = query.toString();
  const suffix = queryString ? `?${queryString}` : "";
  return api<{ results: SocialComment[]; next_cursor: string | null }>(
    `/accounts/${accountId}/comments/${suffix}`,
  );
}

export function getAccountPosts(accountId: number, cursor?: string) {
  const query = cursor ? `?cursor=${encodeURIComponent(cursor)}` : "";
  return api<{
    results: DiscoveredPost[];
    count: number;
    next_cursor: string | null;
    sync: AccountPostSync;
    limitation: string;
  }>(`/accounts/${accountId}/posts/${query}`);
}

export function queueAccountSync(accountId: number) {
  return api<{ detail: string; task_id: string }>(`/accounts/${accountId}/sync/`, {
    method: "POST",
  });
}

export function sendAccountCommentReply(
  accountId: number,
  payload: { post_id: string; comment_id: string; message: string },
) {
  return api(`/accounts/${accountId}/comments/`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
