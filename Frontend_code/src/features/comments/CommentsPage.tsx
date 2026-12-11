"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  getAccountPosts,
  queueAccountSync,
} from "@/features/accounts/api/accounts";
import { useWorkspace } from "@/features/workspace/WorkspaceProvider";
import PageHeader from "@/features/workspace/PageHeader";
import { inputClass } from "@/shared/styles/form";
import type {
  AccountPostSync,
  DiscoveredPost,
} from "@/shared/types/workspace";

export default function CommentsPage() {
  const {
    accounts,
    comments,
    commentsNextCursor,
    commentsAccountId,
    commentPostId,
    replyTarget,
    replyText,
    setComments,
    setCommentsAccountId,
    setCommentPostId,
    setReplyText,
    setReplyTarget,
    setError,
    setNotice,
    loadComments,
    submitReply,
  } = useWorkspace();
  const selectedAccount = accounts.find(
    (account) => account.id === Number(commentsAccountId),
  );
  const [posts, setPosts] = useState<DiscoveredPost[]>([]);
  const [postCount, setPostCount] = useState(0);
  const [postsNextCursor, setPostsNextCursor] = useState<string | null>(null);
  const [sync, setSync] = useState<AccountPostSync | null>(null);
  const [limitation, setLimitation] = useState("");
  const [loadingPosts, setLoadingPosts] = useState(false);
  const [loadingOlderPosts, setLoadingOlderPosts] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [queueingSync, setQueueingSync] = useState(false);

  const refreshPosts = useCallback(async (accountId: number) => {
    setLoadingPosts(true);
    try {
      const response = await getAccountPosts(accountId);
      setPosts(response.results);
      setPostCount(response.count);
      setPostsNextCursor(response.next_cursor);
      setSync(response.sync);
      setLimitation(response.limitation);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load discovered posts.");
    } finally {
      setLoadingPosts(false);
    }
  }, [setError]);

  async function loadOlderPosts() {
    if (!selectedAccount || !postsNextCursor) return;
    setLoadingOlderPosts(true);
    try {
      const response = await getAccountPosts(selectedAccount.id, postsNextCursor);
      setPosts((current) => [...current, ...response.results]);
      setPostsNextCursor(response.next_cursor);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load older posts.");
    } finally {
      setLoadingOlderPosts(false);
    }
  }

  useEffect(() => {
    if (!selectedAccount?.configured) {
      setPosts([]);
      setPostCount(0);
      setPostsNextCursor(null);
      setSync(null);
      setLimitation("");
      return;
    }
    void refreshPosts(selectedAccount.id);
  }, [refreshPosts, selectedAccount?.id, selectedAccount?.configured]);

  async function requestSync() {
    if (!selectedAccount) return;
    setError("");
    setNotice("");
    setQueueingSync(true);
    try {
      const response = await queueAccountSync(selectedAccount.id);
      setNotice(`${response.detail} Refresh this panel to see progress.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not queue post and comment sync.");
    } finally {
      setQueueingSync(false);
    }
  }

  function choosePost(postId: string) {
    setCommentPostId(postId);
    setComments([]);
    setReplyTarget("");
  }

  async function loadNextPage() {
    if (!commentsNextCursor) return;
    setLoadingMore(true);
    await loadComments(commentsNextCursor);
    setLoadingMore(false);
  }

  const isTikTok = selectedAccount?.platform === "tiktok";
  const isX = selectedAccount?.platform === "x";

  return (
    <section className="page-panel comments-panel">
      <PageHeader eyebrow="COMMUNITY" title="Comments and mentions" description="Discover account posts, import API-accessible comment history, and reply from this workspace. Availability depends on each platform&apos;s API permissions and limits."/>

      <div className="comments-filters">
        <label className="block text-sm">
          Connected account
          <select
            className={inputClass}
            value={commentsAccountId}
            onChange={(event) => {
              setCommentsAccountId(event.target.value);
              setCommentPostId("");
              setComments([]);
              setReplyTarget("");
              setPosts([]);
              setPostCount(0);
              setPostsNextCursor(null);
              setSync(null);
              setLimitation("");
            }}
          >
            <option value="">Select connected account</option>
            {accounts
              .filter((account) => account.configured)
              .map((account) => (
                <option key={account.id} value={account.id}>
                  {account.display_name} ({account.platform})
                </option>
              ))}
          </select>
        </label>

        {selectedAccount && !isX && (
          <label className="block text-sm">
            Discovered post or video
            <select
              className={inputClass}
              value={posts.some((post) => post.id === commentPostId) ? commentPostId : ""}
              onChange={(event) => choosePost(event.target.value)}
            >
              <option value="">Choose a discovered post</option>
              {posts.map((post) => (
                <option key={post.id} value={post.id}>
                  {post.title || post.text || post.id}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>

      {!selectedAccount && (
        <section className="comments-empty-state">
          <div>
            <p className="eyebrow">GET STARTED</p>
            <h2>Choose an account to see its conversations</h2>
            <p>
              Select a connected account above to discover its posts and load
              available comments or mentions.
            </p>
          </div>
          <Link href="/accounts">Manage connected accounts</Link>
        </section>
      )}

      {selectedAccount && (
        <section className="discovery-panel">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="font-medium">Post discovery and history sync</h2>
              <p className="mt-1 text-sm text-slate-600">
                {loadingPosts
                  ? "Loading discovered posts…"
                  : `${postCount} posts discovered${sync?.posts_backfill_complete ? " · history scan complete" : " · history scan in progress"}`}
                {sync?.last_synced_at
                  ? ` · last sync ${new Date(sync.last_synced_at).toLocaleString()}`
                  : ""}
              </p>
              {sync?.error_code && (
                <p className="mt-1 text-sm text-amber-800">
                  Sync needs attention: {sync.error_code}
                </p>
              )}
              {limitation && (
                <p className="mt-2 max-w-3xl text-sm text-amber-900">{limitation}</p>
              )}
            </div>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => void refreshPosts(selectedAccount.id)}
                disabled={loadingPosts}
                className="rounded-lg border bg-white px-3 py-2 text-sm disabled:opacity-50"
              >
                Refresh
              </button>
              <button
                type="button"
                onClick={() => void requestSync()}
                disabled={queueingSync}
                className="rounded-lg bg-slate-900 px-3 py-2 text-sm text-white disabled:opacity-50"
              >
                {queueingSync ? "Queueing…" : "Sync now"}
              </button>
            </div>
          </div>

          {posts.length > 0 && (
            <ul className="mt-3 divide-y">
              {posts.slice(0, 5).map((post) => (
                <li key={post.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                  <div className="min-w-0">
                    <p className="truncate font-medium">
                      {post.title || post.text || post.id}
                    </p>
                    <p className="text-xs text-slate-500">
                      {post.published_at
                        ? new Date(post.published_at).toLocaleString()
                        : "Publication date unavailable"}
                      {post.comments_error_code
                        ? ` · comments unavailable (${post.comments_error_code})`
                        : post.comments_backfill_complete
                          ? " · comment history imported"
                          : " · importing comments"}
                    </p>
                  </div>
                  {post.permalink && (
                    <a
                      className="shrink-0 underline"
                      href={post.permalink}
                      target="_blank"
                      rel="noreferrer"
                    >
                      View post
                    </a>
                  )}
                </li>
              ))}
            </ul>
          )}
          {postsNextCursor && (
            <button
              type="button"
              onClick={() => void loadOlderPosts()}
              disabled={loadingOlderPosts}
              className="mt-3 rounded-lg border bg-white px-3 py-2 text-sm disabled:opacity-50"
            >
              {loadingOlderPosts ? "Loading…" : "Load older posts"}
            </button>
          )}
        </section>
      )}

      {selectedAccount && !isX && !isTikTok && (
        <label className="block text-sm">
          Or enter a post or video ID manually
          <input
            className={inputClass}
            value={commentPostId}
            onChange={(event) => setCommentPostId(event.target.value)}
            placeholder="Platform post or video ID"
          />
        </label>
      )}

      {isTikTok ? (
        <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">
          TikTok public-video discovery may be available after granting the
          video.list permission. The current TikTok API integration does not
          support reading or replying to comments.
        </p>
      ) : selectedAccount ? (
        <div>
          <button
            type="button"
            onClick={() => void loadComments()}
            disabled={!isX && !commentPostId.trim()}
            className="rounded-lg border px-3 py-2 text-sm disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isX ? "Load mentions" : "Load comments"}
          </button>
          {!isX && !commentPostId.trim() && (
            <p className="mt-2 text-sm text-slate-600">
              Choose a discovered post or enter its ID to load comments.
            </p>
          )}
          {isX && (
            <p className="mt-2 text-sm text-slate-600">
              X returns mentions for this account; per-post reply threads are not
              available through this integration.
            </p>
          )}
        </div>
      ) : null}

      {comments.length > 0 && (
        <ul className="space-y-3">
          {comments.map((comment) => (
            <li key={comment.id} className="comment-card">
              <p className="whitespace-pre-wrap">{comment.text}</p>
              <p className="mt-1 text-xs text-slate-500">
                {comment.author}
                {comment.created_at
                  ? ` · ${new Date(comment.created_at).toLocaleString()}`
                  : ""}
              </p>
              {comment.metrics && Object.keys(comment.metrics).length > 0 && (
                <p className="mt-1 text-xs text-slate-500">
                  {Object.entries(comment.metrics)
                    .map(([key, value]) => `${key.replaceAll("_", " ")}: ${value}`)
                    .join(" · ")}
                </p>
              )}
              <button
                type="button"
                onClick={() => setReplyTarget(comment.id)}
                className="mt-2 text-xs underline"
              >
                Reply
              </button>
            </li>
          ))}
        </ul>
      )}

      {commentsNextCursor && (
        <button
          type="button"
          onClick={() => void loadNextPage()}
          disabled={loadingMore}
          className="rounded-lg border px-3 py-2 text-sm disabled:opacity-50"
        >
          {loadingMore ? "Loading…" : "Load more comments"}
        </button>
      )}

      {replyTarget && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            void submitReply();
          }}
          className="border-t pt-4"
        >
          <label className="block text-sm">
            Reply
            <textarea
              className={`${inputClass} h-20`}
              value={replyText}
              onChange={(event) => setReplyText(event.target.value)}
            />
          </label>
          <button className="mt-2 rounded-lg bg-slate-900 px-3 py-2 text-sm text-white">
            Send reply
          </button>
        </form>
      )}
    </section>
  );
}
