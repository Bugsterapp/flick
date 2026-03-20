# Flick — Automated UX Bug Detection from PostHog Session Replays

Automatically find bugs in web applications by analyzing PostHog session replay data — without anyone having to watch a single replay. PostHog records user sessions as DOM snapshots (via rrweb). Flick pulls those snapshots, parses raw DOM state, network requests, navigation events, and console logs, then runs heuristic detectors and AI analysis to surface actionable issues with direct links to the exact moment in the replay where the bug occurred.

## Features

- **AI-Powered Issue Detection** — Analyzes PostHog session replays to find rage clicks, dead clicks, error states, slow pages, form abandonment, navigation confusion, broken elements, and API failures
- **15 Heuristic Detectors** — Content overflow, data transformation errors, redirect loops, payload bloat, waterfall delays, asset loading failures, skeleton persistence, DOM flicker, silent failures, and more
- **Agentic Analysis** — LLM agent with Gemini function calling that reads session timelines and takes targeted screenshots to visually verify bugs
- **Embedded Replay Viewer** — View the PostHog session replay directly alongside the issue details
- **Severity Classification** — Issues are classified as critical, high, medium, or low with auto-escalation by frequency
- **Issue Deduplication** — Same logical bug across sessions shares a fingerprint and groups into a single issue
- **Review Queue** — Human-in-the-loop approval workflow for detected issues before they go live
- **Linear Integration** — Create Linear issues directly from detected UX problems
- **Slack Integration** — Send notifications and critical alerts to Slack
- **Multi-Project Support** — Connect multiple PostHog projects

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Frontend | Next.js 16 (App Router), TypeScript, Tailwind CSS |
| Backend | Python 3.12, FastAPI, SQLAlchemy (async), Playwright |
| Database | Supabase Postgres |
| Auth | Supabase Auth |
| AI | Google Gemini (primary), Anthropic Claude (optional) |
| Observability | Sentry, Braintrust |
| Infrastructure | GCP Cloud Run, Terraform, Vercel |

## Quick Start

### Prerequisites

- [uv](https://docs.astral.sh/uv/) (Python package manager)
- [Bun](https://bun.sh/) 1.x (frontend runtime)
- A Supabase project (database + auth)
- A Google Gemini API key (for AI analysis)
- A PostHog account with session recordings enabled

### 1. Clone and configure

```bash
git clone <repo-url> && cd flick
```

Create `backend/.env`:

```env
DATABASE_URL=postgresql+asyncpg://postgres:[PASSWORD]@db.[REF].supabase.co:5432/postgres
SUPABASE_URL=https://[REF].supabase.co
SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
GEMINI_API_KEY=...
LLM_PROVIDER=gemini
```

Create `frontend/.env.local`:

```env
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_SUPABASE_URL=https://[REF].supabase.co
NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
```

### 2. Start development

```bash
./flick start
```

This installs all dependencies and starts both services:

| Service | URL | Description |
|---------|-----|-------------|
| Frontend | http://localhost:3000 | Next.js web app |
| Backend | http://localhost:8000 | FastAPI REST API |

Press `Ctrl+C` to stop both.

### 3. Create an account

1. Open http://localhost:3000
2. Sign up with Supabase Auth
3. You'll be redirected to the dashboard

### 4. Connect PostHog

1. Go to **Settings** → **New Project**
2. Enter your project name and PostHog host (US or EU)
3. Enter your [PostHog Personal API Key](https://us.posthog.com/settings/user-api-keys) (read access to session recordings)
4. Enter your PostHog Project ID
5. Click **Create Project**

### 5. Analyze sessions

1. Go to the **Issues** dashboard
2. Select how many sessions to analyze
3. Click **Analyze Sessions**
4. Issues appear as they're detected

### 6. (Optional) Connect integrations

**Linear:** Settings → Linear section → add API key + Team ID

**Slack:** Settings → Slack section → add Incoming Webhook URL

## Flick CLI

The `flick` script at the project root is the single entry point for development and deployment.

```bash
./flick start              # Install deps + start backend & frontend
./flick deploy             # Build, push, and deploy backend to Cloud Run
./flick deploy --skip-build  # Re-deploy existing image
./flick help               # Show all commands
```

On first clone, make it executable: `chmod +x flick`.

## Project Structure

```
flick/
├── flick                         # Developer CLI (start, deploy)
├── frontend/                     # Next.js 16 (App Router)
│   ├── src/app/
│   │   ├── auth/                 # Login & signup
│   │   └── dashboard/            # Issues board, issue detail, settings, review queue
│   ├── src/components/           # Reusable UI components
│   └── src/lib/                  # API client, auth, utilities
├── backend/                      # Python FastAPI
│   ├── app/
│   │   ├── main.py               # FastAPI entry point
│   │   ├── models/               # SQLAlchemy models
│   │   ├── routers/              # API endpoints
│   │   ├── services/             # LLM client, PostHog client, Slack/Linear
│   │   └── workers/              # Session processing orchestrator
│   └── src/posthog_pipeline/     # Core analysis pipeline
│       ├── ingestion/            # Blob fetching, event parsing, session discovery
│       ├── extraction/           # Stream extraction (DOM, network, console, etc.)
│       ├── detection/            # 15 heuristic detectors + clustering
│       ├── rendering/            # Playwright + rrweb screenshot/video capture
│       ├── verification/         # LLM analysis, agentic analyzer, prompt building
│       └── filtering/            # Feedback rules, issue filtering
├── infra/                        # Terraform (GCP Cloud Run, secrets)
│   └── scripts/                  # deploy.sh, update-secret.sh
├── db/                           # Supabase migrations
└── docs/                         # OAuth, PostHog, pipeline documentation
```

## How It Works

1. **Session Fetching** — The backend queries PostHog's API for recent session recordings, prioritizing those with frustration signals (rage clicks, dead clicks, errors)

2. **Two-Pass Detection:**
   - **Deterministic pass** — Identifies clear signals: rage clicks, console errors, network failures, slow page loads
   - **AI pass** — Sends the session event timeline to Claude for deeper analysis, catching subtler issues like navigation confusion and form abandonment

3. **Issue Storage** — Detected issues are stored with full context: type, severity, description, affected elements, user journey steps, and technical details

4. **Replay Embedding** — The backend uses PostHog's sharing API to generate embed tokens, allowing session replays to be viewed directly in the issue detail page

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/auth/me` | Return current Supabase user |
| GET | `/api/projects` | List projects |
| POST | `/api/projects` | Create project |
| GET | `/api/projects/{id}/issues` | List issues (with filters) |
| GET | `/api/projects/{id}/issues/{issue_id}` | Get issue detail |
| PATCH | `/api/projects/{id}/issues/{issue_id}` | Update issue status |
| GET | `/api/projects/{id}/issues/stats` | Issue statistics |
| POST | `/api/projects/{id}/analysis/start` | Start analysis run |
| GET | `/api/projects/{id}/analysis/runs` | List analysis runs |
| GET | `/api/projects/{id}/integrations` | List integrations |
| PUT | `/api/projects/{id}/integrations/{type}` | Save integration config |
| POST | `/api/projects/{id}/integrations/linear/send` | Send to Linear (pass `issue_id` in body) |
| POST | `/api/projects/{id}/integrations/slack/send` | Send to Slack (pass `issue_id` in body) |

## Environment Variables

### Backend

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_URL` | — | Supabase Postgres connection string |
| `SUPABASE_URL` | — | Supabase project URL |
| `SUPABASE_PUBLISHABLE_KEY` | — | Used to validate bearer tokens via Supabase Auth |
| `ANTHROPIC_API_KEY` | — | Required for AI analysis |
| `CORS_ALLOW_ORIGINS` | `http://localhost:3000,http://frontend:3000` | Comma-separated frontend origins allowed to call the API |

### Frontend

| Variable | Default | Description |
|----------|---------|-------------|
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | Backend API URL (privileged operations) |
| `NEXT_PUBLIC_SUPABASE_URL` | — | Supabase project URL |
| `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | — | Supabase publishable client key (`sb_publishable_...`) |

## Development

To run services individually for development:

**Backend:**
```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

**Frontend:**
```bash
cd frontend
bun install
bun run dev
```

**Database (optional local fallback):**
```bash
docker compose --profile local-db up postgres
```

**Guard against legacy key names:**
```bash
./check-no-legacy-supabase-keys.sh
```

### Supabase schema setup

Apply the migration in `db/supabase/migrations/001_supabase_auth_db.sql` using the Supabase SQL editor or CLI before first run.

## Deploy frontend to Vercel (Bun runtime)

1. Set the Vercel project **Root Directory** to `frontend`.
2. Keep Bun runtime enabled via `frontend/vercel.json` (`bunVersion: "1.x"`).
3. Set frontend env var in Vercel:
   - `NEXT_PUBLIC_API_URL=https://<your-backend-domain>`
   - `NEXT_PUBLIC_SUPABASE_URL=https://<your-project-ref>.supabase.co`
   - `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=sb_publishable_...`
4. Configure backend CORS in the backend deployment:
   - `CORS_ALLOW_ORIGINS=https://<your-vercel-domain>,https://<your-preview-domain>`
5. Set backend Supabase env vars in deployment:
   - `SUPABASE_URL=https://<your-project-ref>.supabase.co`
   - `SUPABASE_PUBLISHABLE_KEY=sb_publishable_...`

If your backend is deployed separately, make sure both `NEXT_PUBLIC_API_URL` and `CORS_ALLOW_ORIGINS` are updated together whenever the frontend domain changes.

## Issue Types Detected

| Type | Description |
|------|-------------|
| Rage Click | Rapid repeated clicks on the same element |
| Dead Click | Click with no page response |
| Error State | User encounters JS error or failed API call |
| Slow Page | Page load exceeding 3 seconds |
| Form Abandonment | User starts a form but doesn't submit |
| Navigation Confusion | User goes back and forth between pages |
| Broken Element | Click on element that should be interactive but isn't |
| API Failure | Network request returns 4xx/5xx |

## License

MIT
