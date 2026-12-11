# Personal Social Media Management Agent

Local-first MVP scaffold. Social API access is opt-in and requires owner-supplied credentials and platform approvals.

## Local startup

1. Copy `.env.example` to `.env` and use local-only values.
   The example key is for local development only. Production requires a private `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=false`, a Fernet token-encryption key, a Redis `CACHE_URL`, explicit host and HTTPS CSRF settings; Django refuses to start if these are missing.
2. Run `docker compose up --build`.
3. Open `http://localhost:8081` (override the host port with `NGINX_PORT` if needed).
4. Create the owner locally with:
   `docker compose exec api python manage.py createsuperuser`
5. Apply migrations automatically on first container startup after:
   `docker compose exec api python manage.py migrate`

The API is `/api`; health is `/api/health/`.

## Frontend source layout

The Next.js frontend lives under `Frontend_code/src/`: routes and styles are in
`src/app/`; feature pages, feature-specific API clients, and feature hooks live
under `src/features/`. Shared HTTP transport, cross-feature types, styles,
configuration, and utilities live under `src/shared/`. `src/lib/api.ts` is a
compatibility re-export; new code should import the transport from
`src/shared/api/client.ts`.
The authenticated workspace has separate App Router pages for `/dashboard`,
`/create`, `/agent`, `/accounts`, `/posts`, `/comments`, `/analytics`, and
`/inbox`; sign-in lives at `/login`.

## Backend source layout

The backend uses `manage.py startapp`-scaffolded Django apps. Shared product
domains live in `Backend_code/social_apps/` (`accounts`, `publishing`,
`media_library`, `inbox`, `analytics`, and `agent`). Provider implementations
live in `Backend_code/platforms/`, with an app for each supported provider:
Facebook, Instagram, LinkedIn, YouTube, X, and TikTok. Meta's shared OAuth,
token exchange, and Page discovery live in `platforms/meta.py`; Facebook Page
operations are implemented in `platforms/facebook/providers.py`, and Instagram
professional-account operations are implemented in
`platforms/instagram/providers.py`. The Meta app credentials remain shared,
while OAuth callbacks and permission scopes are platform-specific.

Domain model definitions, serializers, services, views, URL registrations,
and Celery task implementations now live with their corresponding domain apps.
`core` retains the established migration history, common integration/OAuth
utilities, and compatibility exports. Domain models explicitly keep the
existing `core` model labels and database table names, so this source move does
not require table renames or fake migrations; `makemigrations --check` should
remain clean. Existing `core.*` task names are preserved for queued and
scheduled work, while `core.*` view, serializer, and service imports remain
thin compatibility re-exports.

Freelancer and Fiverr are marketplace workflows, not social publishing
providers. They are not integrated or enabled; add them as marketplace-specific
apps only after defining their API, authorization, and workflow requirements.

## Environment

- Set `GEMINI_API_KEY` in the project `.env` to enable Gemini drafting and caption adaptation; the key is read by the backend and is never sent to the browser. `GEMINI_MODEL` defaults to `gemini-3.6-flash`; replace any existing `gemini-2.0-flash` value because Google shut that model down in June 2026. Leave the key empty to disable generation. Recreate the API container after changing either setting.
- Comment analysis is separately opt-in: set `AI_COMMENT_ANALYSIS_ENABLED=true` and configure `GEMINI_API_KEY`. Comment text and platform name are sent to Gemini for classification; author identifiers are not sent. Analysis does not publish replies or take moderation actions.
- Social credentials are not bundled or stored by this scaffold. Official adapters stay disabled until credentials and approved permissions are configured.
- Media uploads are stored as private, authenticated Cloudinary assets when `CLOUDINARY_URL` is configured; without it, uploads continue to use local `MEDIA_ROOT` storage under `./media`.
- Existing local uploads are not transferred automatically; re-upload them after configuring Cloudinary if you want those assets stored there.
- Instagram publishing gives Meta a Cloudinary signed delivery URL for only the selected JPEG. Assets remain authenticated in Cloudinary, but anyone with the generated signed URL can fetch that image; Cloudinary delivery signatures are not time-limited by this app.
- Configure `CLOUDINARY_URL` from Cloudinary's API environment settings in `.env` using the `cloudinary://<api_key>:<api_secret>@<cloud_name>` format. Never commit or share the value. Set `PUBLIC_MEDIA_BASE_URL` to `https://res.cloudinary.com/<cloud_name>`, using the same cloud name as `CLOUDINARY_URL`; this is Cloudinary's delivery base, not your app's URL.
- Sentry starts only when `SENTRY_DSN` is set. Request bodies, cookies, authorization headers, and query strings are scrubbed before events are sent; tracing defaults to a 10% sample rate.
- Browser login bootstraps the Django CSRF cookie at `/api/auth/csrf/` and sends it as `X-CSRFToken`; all session-authenticated unsafe API requests use the same CSRF protection.
- Create the initial owner using `createsuperuser`. Login accepts that user's email regardless of the username chosen during setup.
- OAuth tokens are encrypted in PostgreSQL with `SOCIAL_TOKEN_ENCRYPTION_KEY`. Generate a Fernet key with:
  `docker compose run --rm api python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
  Put it only in `.env`, back it up securely, and do not change it without first re-encrypting stored tokens.

## Social OAuth setup

1. Register OAuth apps with each platform and enter the client IDs/secrets and exact callback URLs from `.env.example` in `.env`. If `NGINX_PORT` changes, update the callback and return URLs to use that same port, and register the exact callback URLs in each provider dashboard. Never put app secrets in frontend variables or source control.
2. Set `SOCIAL_TOKEN_ENCRYPTION_KEY` before starting the API. Restart services after changing `.env` with `docker compose up -d --force-recreate api worker beat`.
3. Use the dashboard's **Connect** buttons. OAuth `state` is random, single-use, expires after ten minutes, and X uses PKCE. The callback queries the official provider API and stores tokens encrypted.
4. Request only permissions approved for your developer app. Facebook Page authorization requests Page permissions, including `read_insights`; Instagram authorization requests Instagram permissions plus linked-Page access, including `instagram_manage_insights`. Configure the matching Meta products and permissions in the Meta app dashboard; app review or advanced access may be required, and existing Meta accounts must reconnect to grant added scopes. YouTube Analytics uses the existing `https://www.googleapis.com/auth/youtube.readonly` scope; enable the YouTube Analytics API in the Google project. LinkedIn scopes can be adjusted with `LINKEDIN_SCOPES`; member post/comment reading needs approved `r_member_social` access, for example `LINKEDIN_SCOPES=openid profile w_member_social r_member_social`, and existing accounts must reconnect after changing scopes. TikTok video discovery requests `video.list`; existing TikTok accounts must reconnect to grant it. Meta, LinkedIn, YouTube, X, and TikTok may require app review, product enablement, billing, or approved API access.
5. LinkedIn and TikTok require HTTPS callback URLs; TikTok also requires a publicly reachable callback. Use a configured HTTPS deployment or secure development tunnel. Instagram and Facebook media publishing require Cloudinary storage and a matching `PUBLIC_MEDIA_BASE_URL=https://res.cloudinary.com/<cloud_name>` so Meta can fetch the signed media URL; `localhost` is not involved in media delivery.

The dashboard offers OAuth connections for Facebook Pages, Instagram professional accounts, LinkedIn, YouTube, X, and TikTok. `GET /api/publishing/capabilities/` returns the formats and media constraints implemented for each platform; the composer only offers formats reported by this endpoint. The API also exposes authenticated provider readiness at `GET /api/integrations/providers/`, account post discovery at `GET /api/accounts/{id}/posts/`, manual post/comment sync at `POST /api/accounts/{id}/sync/`, cursor-paginated comment operations at `GET|POST /api/accounts/{id}/comments/`, the unified inbox at `GET /api/inbox/`, and local token removal at `POST /api/accounts/{id}/disconnect/`.

Supported publishing formats are platform-specific: Facebook Pages support text/image feed posts and video Reels; Instagram professional accounts support JPEG/video feed posts, image/video Stories, and video Reels; YouTube supports video uploads, with Shorts eligibility determined by YouTube from the uploaded video's properties; TikTok supports video Direct Posts, with the short-video option using the same API; LinkedIn and X currently support text-only feed posts. Story publishing is not advertised for providers without an implemented, documented Stories API. Facebook Reels require one Cloudinary-hosted MP4; Instagram media requires one JPEG or video and Cloudinary-hosted delivery. YouTube's first caption line is the video title. TikTok defaults to `SELF_ONLY` privacy; change `TIKTOK_PRIVACY_LEVEL` only after confirming the creator's returned privacy options. LinkedIn defaults to `openid profile w_member_social`; restricted comment-reading scopes require developer approval. Unsupported formats and media are rejected by the API rather than reported as successful. Daily account-view history is available through Meta and YouTube Insights; lifetime post views are available from Instagram, YouTube, and TikTok where authorized. X and LinkedIn view analytics are not implemented.

## Unified inbox

The authenticated inbox stores normalized comments and X mentions in PostgreSQL. `SocialInteraction` records are unique per connected account, type, and provider ID, so repeated polling or webhook deliveries update the same record without resetting its read state. Use `GET /api/inbox/`, `POST /api/inbox/{id}/read/`, `POST /api/inbox/read-all/`, and `POST /api/inbox/sync/`. Unread items are in-app notifications; email and push notifications are not configured.

Meta Page `feed` and Instagram `comments` notifications are accepted at `GET|POST /api/webhooks/meta/`. Configure `META_WEBHOOK_VERIFY_TOKEN` and `META_APP_SECRET`, register this callback over public HTTPS in the Meta app dashboard, and enable the Page/Instagram webhook fields. OAuth requests `pages_manage_metadata` and attempts the per-account subscription; reconnect existing Meta accounts to grant the new permission. If the subscription is unavailable, the account shows **Polling only** and can retry it from the dashboard.

Celery Beat polls every five minutes where supported. The first sync discovers owned posts and advances provider pagination cursors in bounded batches; it then checks recent posts for new comments and continues importing older comment pages without rescanning completed history. Per-account discovery progress, per-post comment cursors, and imported posts are stored in PostgreSQL. Use **Sync now** or wait for the next scheduled cycle; the **Comments and mentions** page lists discovered posts and shows whether the history scan is complete.

History is limited to content exposed to the authorized account by each provider API, its retention window, permissions, and quotas; it cannot guarantee every historical item. Facebook Pages and Instagram Professional accounts use Meta Graph API post/media and comment pagination. YouTube scans the channel uploads playlist and paginates video comment threads. LinkedIn member post/comment discovery requires approved Community Management API access and the restricted `r_member_social` scope. TikTok discovery uses the public-video list endpoint when `video.list` is granted, but TikTok comment read/reply is not implemented. X discovery can list the account's posts and paginate mentions, but X does not expose every reply thread on each post through this integration; its comments page is mention-focused. X/LinkedIn scopes, TikTok permissions, app review, and platform quotas can require reauthorization or provider approval. YouTube push notifications cover video changes rather than comment events, so comment monitoring uses polling.

## AI comment intelligence

When explicitly enabled, Celery analyzes pending inbox interactions with the configured Gemini model. A Pydantic schema validates the JSON result before it is stored: category, sentiment, priority, urgency, reply recommendation, suggested action, language, importance, priority score, spam score, and a short rationale. New or edited comment text is queued for analysis; failed analyses can be retried from the inbox. Results are advisory only—there is no automatic replying, hiding, or reporting.

## AI reply assistant

The unified inbox can generate a reply draft for collected comments using the configured Gemini model. Set a preferred communication style and optional business/project facts in the dashboard, then choose a target language or use `auto` to match the comment. The comment, draft, style, and supplied knowledge are sent to Gemini; do not enter secrets or private personal data. Generated and edited replies receive a safety review. Replies flagged as inappropriate cannot be approved, and sensitive replies require explicit confirmation. Every reply must be reviewed and approved in the inbox before the separate **Publish approved reply** action calls the connected platform API. Mentions are not eligible for this comment-reply workflow.

## Cross-platform publishing

Use the Gemini writing studio in the cross-platform composer to turn a brief into a starting draft; the result is copied into the campaign source and can also be used in the single-account composer. Select authorized accounts, then choose a format from that platform's API-backed list and create a separate caption, media selection, and optional schedule for each account. Each version has a format-specific preview and requirements and must be reviewed for its platform. **Adapt with Gemini** requests a platform-specific caption when selected. The **Create & publish now** action saves the reviewed versions and queues them through the configured official platform APIs; scheduled versions must be saved instead. Media is uploaded to the existing media library and assigned per version, never copied to every platform automatically.

The selected `content_format` is stored on each Draft, validated against the platform's capabilities when saved, and dispatched through its platform provider. The API remains authoritative even if a client submits a format not offered in the UI. YouTube Shorts and TikTok short-video options use the same video endpoint as their regular video posts; the destination platform controls how they are classified. Each version can be scheduled independently by Celery Beat or published from the cross-post group. The dashboard records attempts and provider IDs. A failure with an uncertain provider outcome is not retried until the owner verifies that the platform did not publish it.

Cross-post data uses one `Content` record with account-specific `Draft` versions, existing `Media` assets, each version's `scheduled_for` field, and `PublishingAttempt` history. AI adaptation sends the original content and selected platform to Gemini only when requested. Publishing uses only the configured official platform APIs.

## Tool-using social media agent

The dashboard's **Social media agent** uses Gemini function calling with Pydantic-validated arguments and server-side tools. It can list connected accounts, read comments already collected in the inbox, classify a comment, generate a safety-reviewed reply draft, create separate platform-specific post drafts, and read available metric snapshots. Comment classification still requires `AI_COMMENT_ANALYSIS_ENABLED=true`; AI replies and tool calling require `GEMINI_API_KEY`.

The LangGraph workflow routes Gemini function calls to monitoring, reply, publishing, and analytics specialist nodes. It stores owner-scoped conversation history in PostgreSQL and includes recent conversation turns as short-term context. Saved reply style and business/project knowledge provide long-term context. Conversation text and returned social content are sent to Gemini when the agent runs; do not include secrets or private personal data.

Publishing a reply is only offered for a reply already approved in the inbox. Publishing posts and scheduling drafts create pending agent actions; a signed-in owner must explicitly confirm each action in the dashboard. Uncertain post or reply outcomes also require checking the platform and explicitly confirming that the content was not published. The reply publisher records each attempt and recovers interrupted attempts as uncertain; it never retries an uncertain outcome automatically. Tool handlers independently scope records to the signed-in owner and validate arguments; model-generated tool calls cannot bypass those checks.

Agent endpoints: `GET|PATCH /api/agent/control/` (emergency stop), `GET /api/agent/conversations/`, `DELETE /api/agent/conversations/{id}/`, `POST /api/agent/run/`, `POST /api/agent/actions/{id}/confirm/`, and `POST /api/agent/actions/{id}/cancel/`. Pausing blocks agent runs, tools, and pending-action confirmations; cancelling actions remains available.

## Analytics intelligence

The Analytics page supports day, week, month, and year view windows (`days=1`, `7`, `30`, or `365`). `GET /api/analytics/report/?days=30` returns owner-scoped account snapshots, daily provider-reported view history, per-account totals for the selected window, and available lifetime post-view totals. `POST /api/analytics/sync/` queues a scoped refresh; Celery Beat also refreshes view analytics daily at 02:15 UTC. Keep both the Celery worker and Beat service running. The Facebook Page metric is `page_media_view`, Instagram uses Insights `views`, and YouTube uses daily YouTube Analytics `views`; YouTube reports can lag by up to 48 hours. Instagram and YouTube post metrics are lifetime totals, and TikTok post `view_count` is available where its API returns it. Post collection is bounded to 25 recent discovered Instagram media and up to 50 discovered YouTube/TikTok posts per refresh. Facebook post-level views, X impressions (not views), LinkedIn analytics, and unsupported/unauthorized metrics are shown as unavailable rather than treated as views.

Existing Meta accounts must reconnect and grant the added insight scopes before these metrics can be collected. Instagram currently provides period totals rather than daily history for its `views` metric. YouTube data is delayed by up to 48 hours in this collector; account metrics and post counts remain separate. Availability also depends on account eligibility, provider app review/access, data retention, and API quotas. `POST /api/analytics/recommendations/` sends the available normalized history and post totals to Gemini with evidence keys; the server rejects invented evidence references, and the prompt distinguishes selected-period account views from lifetime post views.

## Production safeguards and deployment

Login, agent, analytics, and publication endpoints have rate limits. Configure `CACHE_URL` to Redis in production so throttling is shared across API workers. Non-debug settings require a unique 50-character Django secret, token-encryption key, explicit allowed hosts, HTTPS CSRF origins, and Redis. Secure cookies, HTTPS redirects, HSTS, content-type and framing protections are enabled in non-debug mode. Sentry is opt-in and its former hard-coded DSN and public exception-test route have been removed.

No public host, TLS termination setup, or production secrets are selected in this repository. Do not expose the current HTTP-only Compose Nginx service publicly as a production deployment; configure HTTPS at the chosen trusted ingress and set `SECURE_PROXY_SSL_HEADER` forwarding accordingly before deploying. Production provisioning was not run.

The hand-labeled synthetic cases live in `Backend_code/core/tests/comment_intelligence_dataset.json`. The normal test suite mocks Gemini and makes no external calls. To run the optional live accuracy check, configure the opt-in flag and API key, then run `docker compose exec -T -e RUN_AI_EVALUATION=true api pytest -m ai_evaluation`.

Official references: [Meta Graph API](https://developers.facebook.com/docs/graph-api/), [Instagram Platform](https://developers.facebook.com/docs/instagram-platform/), [LinkedIn OAuth](https://learn.microsoft.com/en-us/linkedin/shared/authentication/authorization-code-flow), [LinkedIn Posts and Comments APIs](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api), [YouTube OAuth](https://developers.google.com/identity/protocols/oauth2/web-server), [YouTube Data API](https://developers.google.com/youtube/v3), [X OAuth 2.0](https://docs.x.com/fundamentals/authentication/oauth-2-0/authorization-code), and [TikTok Login Kit](https://developers.tiktok.com/doc/login-kit-web/).

Webhook references: [Meta Graph Webhooks](https://developers.facebook.com/docs/graph-api/webhooks/getting-started/), [Instagram Webhooks](https://developers.facebook.com/documentation/instagram-platform/webhooks/), and [YouTube push notifications](https://developers.google.com/youtube/v3/guides/push_notifications) (video changes, not comments).

## Tests

Backend:
`docker compose run --rm api pytest`

Frontend build:
`docker compose run --rm web npm run build`

## Official platform limits

Instagram, Facebook Pages, X, LinkedIn, YouTube, and TikTok have distinct account types, publishing formats, permissions, app-review requirements, and inbox/analytics availability. This code reports unavailable capabilities and never fabricates a successful publish or metric. Live provider calls require a real, reviewed adapter and owner-authorized credentials.
