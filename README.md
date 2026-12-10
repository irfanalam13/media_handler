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
`src/app/`, reusable UI belongs in `src/components/`, and API helpers live in
`src/lib/`.

## Environment

- Leave `GEMINI_API_KEY` empty to keep AI drafting disabled.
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
4. Request only permissions approved for your developer app. Facebook Page authorization requests Page permissions; Instagram authorization requests Instagram permissions plus linked-Page access. Configure the matching Meta products and permissions in the Meta app dashboard; app review or advanced access may be required. LinkedIn scopes can be adjusted with `LINKEDIN_SCOPES`. Meta, LinkedIn, YouTube, X, and TikTok may require app review, product enablement, billing, or approved API access.
5. LinkedIn and TikTok require HTTPS callback URLs; TikTok also requires a publicly reachable callback. Use a configured HTTPS deployment or secure development tunnel. Instagram image publishing requires Cloudinary storage and a matching `PUBLIC_MEDIA_BASE_URL=https://res.cloudinary.com/<cloud_name>` so Meta can fetch the signed Cloudinary image URL; `localhost` is not involved in image delivery.

The dashboard offers OAuth connections for Facebook Pages, Instagram professional accounts, LinkedIn, YouTube, X, and TikTok. The API also exposes authenticated provider readiness at `GET /api/integrations/providers/`, account comment operations at `GET|POST /api/accounts/{id}/comments/`, the unified inbox at `GET /api/inbox/`, and local token removal at `POST /api/accounts/{id}/disconnect/`.

Supported operations are intentionally explicit: Facebook Page text posts, comments/replies, and Page counts; Instagram single-JPEG posts, comments/replies, and professional-account counts; LinkedIn text posts and comment operations only when the app has the required scopes; YouTube video uploads, comment threads/replies, and channel statistics; X text posts, mentions with public engagement counts, replies, and account metrics; TikTok video direct posts. TikTok defaults to `SELF_ONLY` privacy; change `TIKTOK_PRIVACY_LEVEL` only after confirming the creator's returned privacy options. LinkedIn defaults to `openid profile w_member_social`; restricted comment-reading scopes require developer approval. Unsupported media/capabilities return explicit errors rather than simulated success. Background metrics are currently limited to Meta, YouTube, and X; TikTok/LinkedIn analytics and inbox messaging are not implemented.

## Unified inbox

The authenticated inbox stores normalized comments and X mentions in PostgreSQL. `SocialInteraction` records are unique per connected account, type, and provider ID, so repeated polling or webhook deliveries update the same record without resetting its read state. Use `GET /api/inbox/`, `POST /api/inbox/{id}/read/`, `POST /api/inbox/read-all/`, and `POST /api/inbox/sync/`. Unread items are in-app notifications; email and push notifications are not configured.

Meta Page `feed` and Instagram `comments` notifications are accepted at `GET|POST /api/webhooks/meta/`. Configure `META_WEBHOOK_VERIFY_TOKEN` and `META_APP_SECRET`, register this callback over public HTTPS in the Meta app dashboard, and enable the Page/Instagram webhook fields. OAuth requests `pages_manage_metadata` and attempts the per-account subscription; reconnect existing Meta accounts to grant the new permission. If the subscription is unavailable, the account shows **Polling only** and can retry it from the dashboard.

Celery Beat polls every five minutes where supported: X mentions and comments on up to 25 recent posts published through this app for Facebook, Instagram, LinkedIn, and YouTube. Polling requires the matching provider scopes. TikTok comment retrieval is not available in this integration. YouTube push notifications cover video changes rather than comment events, so comment monitoring uses polling. Provider review, API limits, permissions, and a public HTTPS callback still apply.

## AI comment intelligence

When explicitly enabled, Celery analyzes pending inbox interactions with the configured Gemini model. A Pydantic schema validates the JSON result before it is stored: category, sentiment, priority, urgency, reply recommendation, suggested action, language, importance, priority score, spam score, and a short rationale. New or edited comment text is queued for analysis; failed analyses can be retried from the inbox. Results are advisory only—there is no automatic replying, hiding, or reporting.

## AI reply assistant

The unified inbox can generate a reply draft for collected comments using the configured Gemini model. Set a preferred communication style and optional business/project facts in the dashboard, then choose a target language or use `auto` to match the comment. The comment, draft, style, and supplied knowledge are sent to Gemini; do not enter secrets or private personal data. Generated and edited replies receive a safety review. Replies flagged as inappropriate cannot be approved, and sensitive replies require explicit confirmation. Every reply must be reviewed and approved in the inbox before the separate **Publish approved reply** action calls the connected platform API. Mentions are not eligible for this comment-reply workflow.

## Cross-platform publishing

Use the cross-platform composer to select authorized accounts, then create a separate caption, media selection, and optional schedule for each account. The shared original text is only a starting point: each version must be reviewed for its platform before it can be created. **Adapt with AI** requests a platform-specific caption from Gemini when selected; hashtags are included where appropriate. Media is uploaded to the existing local media library and assigned per version, never copied to every platform automatically.

Current provider format limits are enforced by the official adapters: Facebook Pages, LinkedIn, and X publish text only; Instagram requires one JPEG and a publicly fetchable HTTPS media URL; YouTube and TikTok require one video. The first line of a YouTube version is its title. Each version can be scheduled independently by Celery Beat or published from the cross-post group. The dashboard records attempts and provider IDs. A failure with an uncertain provider outcome is not retried until the owner verifies that the platform did not publish it.

Cross-post data uses one `Content` record with account-specific `Draft` versions, existing `Media` assets, each version's `scheduled_for` field, and `PublishingAttempt` history. AI adaptation sends the original content and selected platform to Gemini only when requested. Publishing uses only the configured official platform APIs.

## Tool-using social media agent

The dashboard's **Social media agent** uses Gemini function calling with Pydantic-validated arguments and server-side tools. It can list connected accounts, read comments already collected in the inbox, classify a comment, generate a safety-reviewed reply draft, create separate platform-specific post drafts, and read available metric snapshots. Comment classification still requires `AI_COMMENT_ANALYSIS_ENABLED=true`; AI replies and tool calling require `GEMINI_API_KEY`.

The LangGraph workflow routes Gemini function calls to monitoring, reply, publishing, and analytics specialist nodes. It stores owner-scoped conversation history in PostgreSQL and includes recent conversation turns as short-term context. Saved reply style and business/project knowledge provide long-term context. Conversation text and returned social content are sent to Gemini when the agent runs; do not include secrets or private personal data.

Publishing a reply is only offered for a reply already approved in the inbox. Publishing posts and scheduling drafts create pending agent actions; a signed-in owner must explicitly confirm each action in the dashboard. Uncertain post or reply outcomes also require checking the platform and explicitly confirming that the content was not published. The reply publisher records each attempt and recovers interrupted attempts as uncertain; it never retries an uncertain outcome automatically. Tool handlers independently scope records to the signed-in owner and validate arguments; model-generated tool calls cannot bypass those checks.

Agent endpoints: `GET|PATCH /api/agent/control/` (emergency stop), `GET /api/agent/conversations/`, `DELETE /api/agent/conversations/{id}/`, `POST /api/agent/run/`, `POST /api/agent/actions/{id}/confirm/`, and `POST /api/agent/actions/{id}/cancel/`. Pausing blocks agent runs, tools, and pending-action confirmations; cancelling actions remains available.

## Analytics intelligence

`GET /api/analytics/report/?days=30` returns owner-scoped account snapshots, normalized audience/content counts, and changes only when at least two snapshots exist in the requested period. `POST /api/analytics/recommendations/` asks Gemini for recommendations tied to evidence keys returned by that report; the server rejects invented evidence references. Current provider integrations expose account-level metrics only. Post-level engagement, reach/impressions, and best-performing content are explicitly reported as unavailable rather than inferred.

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
