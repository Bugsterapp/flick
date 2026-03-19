# PostHog OAuth Integration - Next Steps

The code is fully implemented. Follow these steps to activate and test the integration.

---

## 1. Register a PostHog OAuth Application

PostHog OAuth apps are registered differently depending on your PostHog deployment:

### PostHog Cloud (us.posthog.com / eu.posthog.com)

Contact the PostHog team to register your OAuth application, or use their admin interface if available. You will need to provide:

- **Application name**: `Bugster` (shown to users on the consent screen)
- **Client type**: `Confidential` (server-side application)
- **Redirect URI**: `http://localhost:3000/auth/posthog/callback` (add production URL too)
- **Algorithm**: RS256 (fixed, cannot be changed)

After registration you'll receive:
- **Client ID** (public identifier)
- **Client Secret** (shown only once — copy it immediately)

### Self-hosted PostHog

1. Navigate to Django Admin at `http://your-posthog-host:8010/admin/posthog/oauthapplication/`
2. Click "Add OAuth Application"
3. Fill out the form:
   - **Name**: `Bugster`
   - **Client type**: `Confidential`
   - **Authorization grant type**: `Authorization code`
   - **Redirect URIs**: `http://localhost:3000/auth/posthog/callback`
4. Save the generated **Client ID** and **Client Secret**

---

## 2. Add Environment Variables

Add these lines to `backend/.env`:

```
POSTHOG_OAUTH_CLIENT_ID=your_client_id_here
POSTHOG_OAUTH_CLIENT_SECRET=your_client_secret_here
```

The redirect URI defaults to `http://localhost:3000/auth/posthog/callback` and the PostHog host defaults to `https://us.posthog.com`. Override if needed:

```
POSTHOG_OAUTH_REDIRECT_URI=https://your-domain.com/auth/posthog/callback
POSTHOG_OAUTH_HOST=https://eu.posthog.com
```

---

## 3. Restart the Backend

```bash
cd backend
uv run uvicorn app.main:app --port 8000 --reload
```

---

## 4. Test the Flow

1. Open the app at `http://localhost:3000`
2. Navigate to **Settings**
3. In the **PostHog Connection** section:
   - If you already have a project with a personal API key, you'll see an "Upgrade to OAuth" button
   - If no project exists yet, you'll see a "Connect with PostHog" button
4. Click the connect/upgrade button
5. You'll be redirected to PostHog's OAuth consent screen
6. Select the project you want to grant access to (the flow uses `required_access_level=project` to enforce single-project selection)
7. Approve the access
8. You'll be redirected back to `/auth/posthog/callback`, which exchanges the code for tokens
9. After success, you'll be redirected to Settings showing the OAuth connection status

---

## 5. How It Works

```
User clicks "Connect with PostHog"
  → Frontend requests OAuth URL + PKCE params from backend
  → Backend generates state, code_verifier, code_challenge
  → Frontend stores state + code_verifier in sessionStorage
  → User redirected to posthog.com/oauth/authorize/
  → User selects project scope and approves
  → PostHog redirects to /auth/posthog/callback?code=...&state=...
  → Callback page validates state, sends code + code_verifier to backend
  → Backend exchanges code for access_token + refresh_token via PostHog /oauth/token/
  → Backend stores tokens in integration_credentials
  → Backend also updates project_credentials.posthog_api_key for backward compatibility
  → User redirected to Settings showing "Connected via OAuth"
```

### OAuth Scopes Requested

| Scope | Purpose |
|-------|---------|
| `openid profile email` | User identity (OpenID Connect) |
| `session_recording:read` | List recordings, get metadata, fetch snapshot/blob data |
| `session_recording:write` | Enable/refresh sharing tokens for embed URLs |
| `sharing_configuration:read` | Get sharing state |
| `sharing_configuration:write` | Enable sharing |
| `query:read` | HogQL queries for session events |

### Token Lifecycle

- **Access tokens** expire in ~10 hours (36000 seconds)
- The backend automatically refreshes tokens using the stored refresh token before any PostHog API call
- Refreshed tokens are persisted to both `integration_credentials` and `project_credentials`
- Uses PKCE (Proof Key for Code Exchange) even though we're a confidential client (PostHog requires it)

### Backward Compatibility

- Existing projects using personal API keys continue to work unchanged
- When an OAuth integration exists, the replay processor uses the OAuth token (with auto-refresh) instead of the static personal API key
- The settings page shows an "Upgrade to OAuth" option for projects still using personal API keys

---

## 6. For Production Deployment

1. **Register your production callback URL** with PostHog:
   - Add `https://app.yourdomain.com/auth/posthog/callback` to the OAuth application's redirect URIs
2. **Set production env vars** on your server/hosting:
   ```
   POSTHOG_OAUTH_CLIENT_ID=...
   POSTHOG_OAUTH_CLIENT_SECRET=...
   POSTHOG_OAUTH_REDIRECT_URI=https://app.yourdomain.com/auth/posthog/callback
   POSTHOG_OAUTH_HOST=https://us.posthog.com
   ```
3. Ensure the `POSTHOG_OAUTH_REDIRECT_URI` exactly matches what's registered in PostHog

---

## Files Changed

| File | What |
|------|------|
| `backend/app/config.py` | Added `POSTHOG_OAUTH_CLIENT_ID`, `POSTHOG_OAUTH_CLIENT_SECRET`, `POSTHOG_OAUTH_REDIRECT_URI`, `POSTHOG_OAUTH_HOST` |
| `backend/app/routers/integrations.py` | Added PostHog OAuth endpoints (authorize, callback), PKCE support, token refresh, `get_valid_posthog_token()` |
| `backend/app/workers/replay_processor.py` | Uses OAuth token (with auto-refresh) when available, falls back to personal API key |
| `frontend/src/lib/api.ts` | Added `getPostHogOAuthUrl` and `posthogOAuthCallback` API functions |
| `frontend/src/app/auth/posthog/callback/page.tsx` | New OAuth callback page with PKCE code_verifier handling |
| `frontend/src/app/dashboard/settings/page.tsx` | Replaced `PostHogSettings` with `PostHogIntegrationOAuth` supporting OAuth connect/disconnect + upgrade from API key |
| `backend/.env.example` | Added PostHog OAuth env var placeholders |
