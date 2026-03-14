# UX Monitor — PostHog Session Replay AI Analyzer

Automatically detect UX issues from PostHog session replays using AI analysis. View detected issues alongside embedded replay videos, then send them to Linear or Slack.

## Features

- **AI-Powered Issue Detection** — Analyzes PostHog session replays to find rage clicks, dead clicks, error states, slow pages, form abandonment, navigation confusion, broken elements, and API failures
- **Embedded Replay Viewer** — View the PostHog session replay directly alongside the issue details
- **Severity Classification** — Issues are classified as critical, high, medium, or low
- **Linear Integration** — Create Linear issues directly from detected UX problems
- **Slack Integration** — Send issue notifications to a Slack channel via webhook
- **Multi-Project Support** — Connect multiple PostHog projects

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Frontend | Next.js 14 (App Router), TypeScript, Tailwind CSS |
| Backend | Python 3.12, FastAPI, SQLAlchemy (async) |
| Database | Supabase Postgres |
| Auth | Supabase Auth |
| AI | Anthropic Claude API |
| Infrastructure | Docker Compose |

## Quick Start

### Prerequisites

- Docker and Docker Compose
- A Supabase project
- Bun 1.x (for local frontend development without Docker)
- An Anthropic API key (for AI analysis)
- A PostHog account with session recordings enabled

### 1. Clone and configure

```bash
cd ux-monitor
```

Create a `.env` file in the project root (or set environment variables in `docker-compose.yml`):

```env
DATABASE_URL=postgresql+asyncpg://postgres:[YOUR_DB_PASSWORD]@db.[YOUR_PROJECT_REF].supabase.co:5432/postgres
SUPABASE_URL=https://[YOUR_PROJECT_REF].supabase.co
SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
NEXT_PUBLIC_SUPABASE_URL=https://[YOUR_PROJECT_REF].supabase.co
NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
ANTHROPIC_API_KEY=sk-ant-...
```

Breaking change: legacy key names are no longer supported in this repo. Use `SUPABASE_PUBLISHABLE_KEY` and `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`.

### 2. Start the services

```bash
docker compose up --build
```

This starts three services:

| Service | URL | Description |
|---------|-----|-------------|
| Frontend | http://localhost:3000 | Next.js web app |
| Backend | http://localhost:8000 | FastAPI REST API |
| Supabase | Hosted | Database + Auth |

### 3. Create an account

1. Open http://localhost:3000
2. Click **Sign Up** and create an account with Supabase Auth
3. You'll be redirected to the dashboard

### 4. Connect PostHog

1. Go to **Settings** → **New Project**
2. Enter your project name
3. Select your PostHog host (US or EU cloud)
4. Enter your [PostHog Personal API Key](https://us.posthog.com/settings/user-api-keys) (needs read access to session recordings)
5. Enter your PostHog Project ID (found in your PostHog project settings)
6. Click **Create Project**

### 5. Analyze sessions

1. Go to the **Issues** dashboard
2. Select how many sessions to analyze (10, 25, 50, or 100)
3. Click **Analyze Sessions**
4. Wait for the analysis to complete — issues will appear as they're detected

### 6. (Optional) Connect integrations

**Linear:**
1. Go to **Settings** → **Linear** section
2. Enter your [Linear API key](https://linear.app/settings/api)
3. Enter the destination Linear **Team ID** (UUID)
4. Click **Save**
5. You can now send issues to Linear from issue cards or the issue detail page

**Slack:**
1. Go to **Settings** → **Slack** section
2. Enter your [Slack Incoming Webhook URL](https://api.slack.com/messaging/webhooks)
3. Optionally specify a channel
4. Click **Save**
5. You can now send issue notifications to Slack

## Project Structure

```
ux-monitor/
├── docker-compose.yml
├── frontend/                  # Next.js 14 App Router
│   ├── Dockerfile
│   ├── src/
│   │   ├── app/
│   │   │   ├── auth/          # Login & signup pages
│   │   │   └── dashboard/     # Main app pages
│   │   │       ├── page.tsx           # Issues list
│   │   │       ├── issues/[id]/       # Issue detail + replay
│   │   │       └── settings/          # Project & integration settings
│   │   ├── components/        # Reusable UI components
│   │   └── lib/               # API client, auth, utilities
├── backend/                   # Python FastAPI
│   ├── Dockerfile
│   ├── requirements.txt
│   └── app/
│       ├── main.py            # FastAPI app entry
│       ├── models/            # SQLAlchemy models
│       ├── routers/           # API endpoints
│       ├── services/          # Business logic
│       │   ├── posthog_client.py    # PostHog API wrapper
│       │   ├── analyzer.py          # AI analysis orchestrator
│       │   ├── linear_client.py     # Linear API client
│       │   └── slack_client.py      # Slack webhook client
│       └── workers/           # Background processing
└── db/
    └── init.sql               # Database schema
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
