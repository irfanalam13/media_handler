export type Account = {
  id: number;
  platform: string;
  external_account_id: string;
  display_name: string;
  configured: boolean;
  scopes: string[];
  token_expires_at: string | null;
  webhook_status: string | null;
};
export type ProviderStatus = { platform: string; name: string; available: boolean; detail: string };
export type PublishingFormat = "feed" | "story" | "reel";
export type PublishingCapability = {
  platform: string;
  formats: {
    format: PublishingFormat;
    label: string;
    media_types: ("image" | "video")[];
    media_required: boolean;
    max_media: number;
    detail: string;
  }[];
  unavailable_formats: {
    format: PublishingFormat;
    label: string;
    detail: string;
  }[];
};
export type SocialComment = {
  id: string;
  text: string;
  author: string;
  created_at: string | null;
  metrics?: Record<string, number>;
};
export type DiscoveredPost = {
  id: string;
  title: string;
  text: string;
  media_type: string;
  permalink: string;
  published_at: string | null;
  comments_backfill_complete: boolean;
  comments_error_code: string;
  last_comments_synced_at: string | null;
};
export type AccountPostSync = {
  posts_backfill_complete: boolean;
  last_synced_at: string | null;
  error_code: string;
};
export type PublishingAttempt = {
  id: number;
  attempt_number: number;
  status: "queued" | "publishing" | "succeeded" | "failed" | "unknown";
  error_code: string;
  message: string;
  external_post_id: string;
  safe_to_retry: boolean;
};
export type Draft = {
  id: number;
  content: number | null;
  account: number;
  account_name: string;
  platform: string;
  text: string;
  content_format: PublishingFormat;
  media: number[];
  status: string;
  scheduled_for: string | null;
  external_post_id: string;
  latest_attempt: PublishingAttempt | null;
};
export type MediaAsset = {
  id: number;
  file: string | null;
  filename: string;
  content_type: string;
  created_at: string;
};
export type ContentPublishResult = {
  content_id: number;
  queued_count: number;
  variants: {
    draft_id: number;
    status: string;
    queued: boolean;
    detail: string;
    code?: string;
    task_id?: string;
  }[];
};
export type AnalyticsAccount = {
  account_id: number;
  account_name: string;
  platform: string;
  sample_count: number;
  latest_collected_at: string | null;
  metrics: Record<string, number>;
  changes: Record<string, number>;
  evidence_keys: Record<string, string>;
  history: { collected_at: string; metrics: Record<string, number> }[];
};
export type AnalyticsEvidence = {
  account_id: number;
  account: string;
  platform: string;
  metric: string;
  value: number;
  period_days?: number;
  source?: string;
};
export type AnalyticsViewHistoryPoint = { date: string; views: number };
export type AnalyticsViewPost = {
  account_id: number;
  account_name: string;
  platform: string;
  post_id: string;
  title: string;
  permalink: string;
  published_at: string | null;
  views: number;
  source: string;
  evidence_key: string;
};
export type AnalyticsViewAccount = {
  account_id: number;
  account_name: string;
  platform: string;
  status: string;
  detail: string;
  history_detail: string;
  source: string;
  period_days: number;
  total_views: number | null;
  history: AnalyticsViewHistoryPoint[];
  collected_at: string | null;
  freshness_lag_days: number;
  evidence_key: string | null;
  post_status: string;
  post_detail: string;
  posts: AnalyticsViewPost[];
};
export type AnalyticsReport = {
  period_days: number;
  accounts: AnalyticsAccount[];
  comparisons: Record<string, { account_id: number; account_name: string; platform: string; value: number }[]>;
  evidence: Record<string, AnalyticsEvidence>;
  view_analytics: {
    period_days: number;
    generated_at: string;
    accounts: AnalyticsViewAccount[];
    posts: AnalyticsViewPost[];
  };
  content_performance: { available: boolean; detail: string };
  limitations: string[];
};
export type AnalyticsAdvice = {
  summary: string;
  recommendations: {
    title: string;
    detail: string;
    evidence_keys: string[];
    confidence: "low" | "medium" | "high";
  }[];
};
export type AnalysisResult = {
  category: string;
  sentiment: string;
  priority: string;
  urgency: string;
  requires_reply: boolean;
  suggested_action: string;
  language: string;
  important: boolean;
  priority_score: number;
  spam_score: number;
  rationale: string;
};
export type ReplyPublicationAttempt = {
  attempt_number: number;
  status: "publishing" | "succeeded" | "failed" | "unknown";
  error_code: string;
  message: string;
  external_reply_id: string;
  safe_to_retry: boolean;
};
export type ReplyDraft = {
  id: number;
  text: string;
  language: string;
  status: "draft" | "approved" | "publishing" | "published" | "rejected";
  safety_status: "unreviewed" | "safe" | "sensitive" | "inappropriate";
  safety_reason: string;
  external_reply_id: string;
  approved_at: string | null;
  published_at: string | null;
  updated_at: string;
  latest_attempt: ReplyPublicationAttempt | null;
};
export type ReplyPreferences = { communication_style: string; business_knowledge: string };
export type SocialInteraction = {
  id: number;
  account: number;
  account_name: string;
  platform: string;
  interaction_type: "comment" | "mention";
  external_id: string;
  post_id: string;
  author: string;
  text: string;
  occurred_at: string | null;
  is_read: boolean;
  metrics: Record<string, number>;
  analysis_status: "pending" | "processing" | "completed" | "failed";
  analysis_result: Partial<AnalysisResult>;
  analysis_model: string;
  analysis_error_code: string;
  reply_draft: ReplyDraft | null;
};
export type InboxPage = { count: number; next: string | null; previous: string | null; results: SocialInteraction[] };
export type AnalysisAvailability = { available: boolean; detail: string };
export type AgentToolCall = { name: string; arguments: Record<string, unknown>; result: unknown };
export type AgentMessage = { role: "user" | "assistant"; content: string; tool_calls?: AgentToolCall[] };
export type AgentAction = {
  id: number;
  tool_name: string;
  arguments: Record<string, unknown>;
  summary: Record<string, string>;
  status: "pending" | "completed" | "cancelled";
  result: Record<string, unknown>;
  requires_not_published_confirmation: boolean;
  created_at: string;
};
export type AgentConversation = {
  id: number;
  title: string;
  messages: AgentMessage[];
  actions: AgentAction[];
  is_running: boolean;
  created_at: string;
  updated_at: string;
};
export type AgentRunResult = {
  conversation_id: number;
  response: string;
  tool_calls: AgentToolCall[];
  messages: AgentMessage[];
  actions: AgentAction[];
};
