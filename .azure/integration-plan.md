# Integration Plan

## Backend
- Project: `Backend_code/`
- Local command: `docker compose up --build`; API container runs migrations and Django on port `8000`.
- Direct command: `python manage.py runserver 0.0.0.0:8000` from `Backend_code/`.
- Build/dependencies: Dockerfile; `Backend_code/pyproject.toml`.
- Health: `GET /api/health/`.

## Frontend
- Project: `Frontend_code/`
- Dev: `npm run dev`; build: `npm run build` (run from `Frontend_code/`).
- API seam: `Frontend_code/src/lib/api.ts`; requests use the same-origin `/api` Nginx route.
- Mock data/API files: none found. No frontend or backend mock state switcher.

## API route inventory
- `GET /api/health/`
- `GET /api/auth/csrf/`; `POST /api/auth/login/`; `POST /api/auth/logout/`; `GET /api/auth/me/`
- Accounts: `GET /api/accounts/`; `GET /api/accounts/{id}/`; `POST /api/accounts/{id}/disconnect/`; Meta webhook retry via `POST /api/accounts/{id}/subscribe-webhook/`; comments via `GET, POST /api/accounts/{id}/comments/`
- Provider OAuth: `GET /api/integrations/providers/`; `GET /api/integrations/{platform}/connect/`; callback at `/api/integrations/{platform}/callback/`
- Meta webhooks: `GET, POST /api/webhooks/meta/`; verified callback with queued processing
- Unified inbox: `GET /api/inbox/`; mark status with `POST /api/inbox/{id}/read/` and `POST /api/inbox/read-all/`; queue sync with `POST /api/inbox/sync/`
- Media: `GET, POST /api/media/`; `GET, PUT, PATCH, DELETE /api/media/{id}/`
- Drafts: `GET, POST /api/drafts/`; `GET, PUT, PATCH, DELETE /api/drafts/{id}/`
- Draft actions: `POST /api/drafts/{id}/publish/`; `POST /api/drafts/{id}/schedule/`
- Metrics: `GET /api/metrics/`; `GET /api/metrics/{id}/`
- AI: `POST /api/ai/draft/`
- Agent: `GET /api/agent/conversations/`; `DELETE /api/agent/conversations/{id}/`; `POST /api/agent/run/`; `POST /api/agent/actions/{id}/confirm/`; `POST /api/agent/actions/{id}/cancel/`

## Data and services
- Database: PostgreSQL via `DATABASE_URL`; migrations: `Backend_code/core/migrations/`.
- Migration rule: do not add seed data.
- Services: PostgreSQL, Redis, Django API, Celery worker, Celery Beat, Next.js, Nginx.
- Shared types: none; API shapes are local TypeScript types in `Frontend_code/src/app/page.tsx`.
- Local media: `./media` mounted at `Backend_code`'s `MEDIA_ROOT`; Cloudinary remains a future opt-in.
- Secrets/config: `.env.example`; OAuth client credentials and `SOCIAL_TOKEN_ENCRYPTION_KEY` are owner-supplied.
- Inbox data: `SocialInteraction` stores normalized comment/mention content and read state; a database uniqueness constraint deduplicates provider events. Unread interactions are the in-app notifications; provider webhook payloads are not retained.
- AI data: Pydantic-validated comment classifications are stored on each interaction. Analysis is off by default and sends only comment text and platform name to Gemini when explicitly enabled.

## Integration status/constraints
- Essential: owner login, private drafts/accounts/media/metrics, scheduling, health, explicit unavailable-provider errors.
- Implemented provider OAuth, encrypted credential persistence, provider account discovery, separate cross-platform content versions with per-account media/caption/schedule, Gemini platform-caption adaptation, Celery publishing attempts and safe retry gates, selected publishing/comment operations, Meta webhooks with signature verification, deduplicated inbox storage, read/unread status, scheduled polling, opt-in Pydantic-validated Gemini comment intelligence, AI reply drafts with saved communication preferences and knowledge context, safety review, explicit human approval before reply publication, Meta/YouTube/X account-metric collection, owner-scoped Gemini function calling with Pydantic-validated tools routed through LangGraph monitoring/reply/publishing/analytics specialist nodes, persisted conversation context, a persistent agent emergency stop, and explicit human confirmation for agent-requested publication/scheduling. Reply publications have separate attempt history and uncertain outcomes require owner verification before retry. Live API access remains disabled until owner-supplied credentials and platform approvals are configured.
- The Meta callback auto-subscribes eligible Facebook/Instagram accounts and reports `polling_only` if the provider subscription is unavailable; the owner can retry from the account list. Polling is limited to X mentions and comments on the 25 most recent posts published through this app.
- Analytics reports use real account-level snapshots and evidence-linked Gemini recommendations. Post-level engagement, reach/impressions, and best-performing content are unavailable until provider adapters expose those metrics; no estimates are presented as actuals. Non-debug settings require explicit secrets, HTTPS hosts/CSRF origins, and shared Redis rate-limit storage. The production Nginx configuration still requires a chosen host and TLS ingress before deployment.
- Not yet implemented: LinkedIn/TikTok analytics, TikTok comment retrieval, inbox messaging, email/push notifications, and provider-specific media operations outside the documented supported formats.
- Frontend calls the live backend through `src/lib/api.ts`; retain no-seed-data behavior.
