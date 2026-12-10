# Personal Social Media Management Agent

Status: Approved

## Goal

Create a secure, single-owner social media management application with a Django REST API, a Next.js dashboard, and scheduled background jobs. The initial setup is for local development; it must not provision cloud resources or publish to real accounts until the owner configures credentials and explicitly uses those features.

## Workspace layout

- `Backend_code/`: Django, Django REST Framework, API, data models, and Celery tasks.
- `Frontend_code/`: Next.js dashboard using TypeScript, Tailwind CSS, and Recharts.
- Root: Docker Compose development environment and Nginx reverse proxy configuration.

## Technology

- Python, Django, Django REST Framework
- PostgreSQL
- Redis for cache and Celery broker
- Celery and Celery Beat
- LangGraph, Pydantic, HTTPX
- Google Gemini API for the AI content assistant
- Local media storage for development; leave a clear code/configuration note for future Cloudinary support
- Sentry integration configured through environment variables
- pytest for backend tests
- Next.js with TypeScript, Tailwind CSS, and Recharts
- Docker Compose and Nginx

## MVP capabilities

- Single-owner email/password authentication.
- Connect Instagram, Facebook Pages, X, LinkedIn, YouTube, and TikTok using official platform APIs and owner-authorized credentials.
- Create, edit, review, and schedule post drafts.
- Publish posts on request or through an explicitly scheduled task.
- Calendar view for drafts and scheduled posts.
- Analytics dashboard using metrics returned by connected platforms.
- Inbox/comment management where official API permissions and platform capabilities allow it.
- AI-assisted content drafting through Gemini; generated content remains a draft until the owner chooses to publish or schedule it.
- Celery worker and Beat tasks for scheduled publishing and supported metric synchronization.

## Integration constraints

Platform API access, publishing formats, inbox functionality, and analytics differ by platform and may require app review, approved permissions, or specific account types. Implement provider-specific adapters and report unsupported or unavailable capabilities explicitly; do not simulate successful API operations or return fabricated analytics. Keep unconfigured integrations disabled and make credential setup an explicit owner action.

## Security and operations

- Use Django's password hashing and authentication protections; keep secrets out of source control and load them from environment configuration.
- Restrict the application to its single owner. Protect connected-account credentials and avoid logging tokens or sensitive content.
- Apply CSRF protection and secure cookie settings; use HTTPS and secure production cookie settings when deployed behind a TLS-terminating proxy.
- Validate API inputs and uploaded media; enforce authorization on all private endpoints.
- Provide health checks and structured application logging. Enable Sentry only when a DSN is configured.
- Include safe local-development defaults and a sample environment file containing placeholders only.

## Local development and deployment boundary

Provide Docker Compose services for the web API, frontend, PostgreSQL, Redis, Celery worker, Celery Beat, and Nginx. Nginx routes local frontend and API traffic. Include documented local startup, migrations, tests, and environment setup.

This phase does not deploy to a VPS or cloud provider, create external resources, obtain social-platform approvals, or configure live API credentials. Production hardening and a deployment target can be handled after local validation and explicit approval.

## Acceptance criteria

- The project starts locally through the documented Docker Compose workflow.
- The backend exposes authenticated API endpoints and database migrations for owner, connected accounts, media, drafts, scheduled posts, and supported metrics.
- The frontend provides sign-in and the agreed management views, using live backend APIs rather than mock production data.
- Scheduled work is processed by Celery and Celery Beat; unavailable integrations fail explicitly.
- Automated backend tests cover authentication boundaries, draft/scheduling behavior, and integration failure handling.
- No real social post is sent unless an authorized integration is configured and the owner explicitly requests or schedules publication.
