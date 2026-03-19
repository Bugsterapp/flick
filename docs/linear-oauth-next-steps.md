# Linear OAuth Integration - Next Steps

The code is fully implemented. Follow these steps to activate and test the integration.

---

## 1. Create a Linear OAuth2 Application

1. Go to [linear.app/settings/api/applications/new](https://linear.app/settings/api/applications/new)
   - You need to be a workspace **admin** to create OAuth apps
   - Linear recommends using a dedicated workspace for managing OAuth apps (all admins of that workspace will have access to the app settings)
2. Fill out the form:
   - **Application name**: `Bugster` (or whatever you want users to see on the consent screen)
   - **Redirect callback URLs**: Add `http://localhost:3000/auth/linear/callback`
   - **Webhook URL**: Leave empty (not needed)
3. After creating, you'll see:
   - **Client ID** (public, looks like a UUID)
   - **Client Secret** (private, shown only once -- copy it immediately)

> Since the app is created after Oct 1, 2025, refresh tokens are enabled by default. Access tokens expire in 24 hours and are automatically refreshed by the backend.

---

## 2. Add Environment Variables

Add these two lines to `backend/.env`:

```
LINEAR_OAUTH_CLIENT_ID=your_client_id_here
LINEAR_OAUTH_CLIENT_SECRET=your_client_secret_here
```

The redirect URI defaults to `http://localhost:3000/auth/linear/callback` (configured in `backend/app/config.py`). If you need a different one, also add:

```
LINEAR_OAUTH_REDIRECT_URI=https://your-domain.com/auth/linear/callback
```

---

## 3. Restart the Backend

The backend server needs to pick up the new env vars. If it's running with `--reload`, it should restart automatically after saving `.env`. Otherwise:

```bash
cd backend
uv run uvicorn app.main:app --port 8000 --reload
```

---

## 4. Test the Flow

1. Open the app at `http://localhost:3000`
2. Navigate to **Settings**
3. In the **Linear** section, click **"Integrate with Linear"**
4. You should be redirected to Linear's consent screen
5. Approve the access
6. You'll be redirected back to `/auth/linear/callback`, which exchanges the code and redirects to Settings
7. The Linear section should now show **"Connected to Linear"** with your team(s)
8. If you have multiple teams, select the one you want issues sent to
9. Go to an issue and click **"Send to Linear"** to verify end-to-end

---

## 5. For Production Deployment

When deploying to production:

1. **Add your production callback URL** in the Linear OAuth app settings:
   - Go to [linear.app/settings/api/applications](https://linear.app/settings/api/applications)
   - Edit your app
   - Add your production URL (e.g., `https://app.yourdomian.com/auth/linear/callback`) to the redirect callback URLs
2. **Set production env vars** on your server/hosting:
   ```
   LINEAR_OAUTH_CLIENT_ID=...
   LINEAR_OAUTH_CLIENT_SECRET=...
   LINEAR_OAUTH_REDIRECT_URI=https://app.yourdomain.com/auth/linear/callback
   ```
3. Make sure the `LINEAR_OAUTH_REDIRECT_URI` exactly matches what's registered in Linear (including trailing slashes)

---

## 6. Optional: Submit to Linear Integration Directory

If you want Bugster to appear in Linear's [Integration Directory](https://linear.app/integrations):

1. Fill out the [submission form](https://docs.google.com/forms/d/e/1FAIpQLSdYKtml_JsVv-sXuP4_eiT-l-8K6IaoEQrxdAP_7w-mb1-hSQ/viewform?usp=sf_link)
2. Prepare assets using the [Figma template](https://www.figma.com/community/file/1111754695287344546)
3. Send assets to integrations@linear.app
4. Note: Linear generally accepts integrations from formal companies, not hobby projects

---

## How It Works (Reference)

```
User clicks "Integrate with Linear"
  → Frontend requests OAuth URL from backend
  → Backend generates URL with state (project_id + CSRF nonce)
  → User redirected to linear.app/oauth/authorize
  → User approves on Linear
  → Linear redirects to /auth/linear/callback?code=...&state=...
  → Callback page validates state, sends code to backend
  → Backend exchanges code for access_token + refresh_token
  → Backend fetches teams via GraphQL, stores everything
  → User redirected to Settings showing "Connected"
```

**Token refresh**: Access tokens expire in 24h. The backend automatically refreshes them using the stored refresh token before any Linear API call (`send_to_linear`). The new tokens are persisted back to the database.

**Disconnect**: Clicking "Disconnect" revokes the access token with Linear and deletes the integration credentials from the database.

---

## Files Changed

| File | What |
|------|------|
| `backend/app/config.py` | Added `LINEAR_OAUTH_CLIENT_ID`, `LINEAR_OAUTH_CLIENT_SECRET`, `LINEAR_OAUTH_REDIRECT_URI` |
| `backend/app/services/linear_client.py` | Changed auth header to `Bearer {token}` format |
| `backend/app/routers/integrations.py` | Added OAuth endpoints (authorize, callback), token refresh, updated send_to_linear |
| `frontend/src/lib/api.ts` | Added `getLinearOAuthUrl` and `linearOAuthCallback` API functions |
| `frontend/src/app/auth/linear/callback/page.tsx` | New OAuth callback page |
| `frontend/src/app/dashboard/settings/page.tsx` | Replaced API key form with OAuth button + team picker |
| `backend/.env.example` | Added Linear OAuth env var placeholders |
| `.env.example` | Added Linear OAuth env var placeholders |
