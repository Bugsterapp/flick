# Flick CLI — Fetch Bug Reports

Use the `flick-cli` tool to fetch detailed bug reports from Flick for fixing.

## Setup

Build the CLI (one-time):

```bash
cd cli && cargo build --release
```

The binary is at `cli/target/release/flick-cli`.

## Authentication

Set the `FLICK_TOKEN` environment variable to a valid Supabase auth token. You can get this from the Flick web app (browser dev tools → Application → Local Storage → look for `sb-*-auth-token` → copy the `access_token` value).

## Fetching a Bug Report

```bash
FLICK_TOKEN="<token>" ./cli/target/release/flick-cli get-issue <project_id> <group_id>
```

The `project_id` and `group_id` are UUIDs visible in the Flick dashboard URL:

```
https://app.flickai.co/dashboard/<project_id>/issues?issue=<group_id>
```

### Options

- `--api-url <URL>` or `FLICK_API_URL` — Backend URL (default: `http://localhost:8000`)
- `--token <TOKEN>` or `FLICK_TOKEN` — Auth token

## Output Format

The command outputs a markdown-formatted bug report to stdout containing:

- Bug title, severity, type, affected page URL and element
- Description of what is broken
- Expected behavior for the bug type
- Steps to reproduce (user journey from the session)
- Console errors (ERROR level)
- Failed network requests (4xx/5xx status codes)
- Environment details (browser, OS, timestamp)
- Session replay link with timestamp
- Verification instructions

Use this output directly as context when fixing the bug. The report is identical to the "Copy for AI" button in the Flick issue detail view.

## Example Workflow

When a developer asks you to fix a Flick issue:

1. Get the `project_id` and `group_id` from the Flick URL they provide
2. Run `flick-cli get-issue` to fetch the full bug report
3. Read the report to understand the bug, affected page, steps to reproduce, and errors
4. Navigate to the relevant source code and implement the fix
5. Verify the fix addresses the steps and errors described in the report
