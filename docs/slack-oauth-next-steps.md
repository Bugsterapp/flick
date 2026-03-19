# Slack OAuth Integration - Next Steps

The code is fully implemented. Follow these steps to activate and test the integration.

---

## 1. Create a Slack App

1. Go to [api.slack.com/apps](https://api.slack.com/apps)
2. Click **"Create New App"** > **"From scratch"**
3. Fill out the form:
   - **App Name**: `Bugster` (or `Bugster UX Monitor` -- this is what users see on the consent screen)
   - **Pick a workspace**: Select the Slack workspace you want to develop against
4. You'll land on the app's **Basic Information** page

---

## 2. Configure OAuth & Permissions

1. In the left sidebar, click **"OAuth & Permissions"**
2. Under **Redirect URLs**, click **"Add New Redirect URL"** and add:
   ```
   http://localhost:3000/auth/slack/callback
   ```
   Then click **"Save URLs"**
3. Scroll down to **Bot Token Scopes** and add these three scopes:

   | Scope | Why |
   |-------|-----|
   | `chat:write` | Post messages to channels the bot is added to |
   | `channels:read` | List public channels (for the channel picker in settings) |
   | `groups:read` | List private channels the bot has been invited to |

> Do **not** add User Token Scopes -- the app only needs bot-level access.

---

## 3. Copy Credentials

1. Go back to **"Basic Information"** in the sidebar
2. Under **App Credentials**, you'll see:
   - **Client ID**
   - **Client Secret** (click "Show" to reveal)
3. Add these to `backend/.env`:
   ```
   SLACK_CLIENT_ID=your_client_id_here
   SLACK_CLIENT_SECRET=your_client_secret_here
   ```

The redirect URI defaults to `http://localhost:3000/auth/slack/callback` (configured in `backend/app/config.py`). If you need a different one, also add:

```
SLACK_OAUTH_REDIRECT_URI=https://your-domain.com/auth/slack/callback
```

---

## 4. Restart the Backend

The backend server needs to pick up the new env vars. If it's running with `--reload`, it should restart automatically after saving `.env`. Otherwise:

```bash
cd backend
uv run uvicorn app.main:app --port 8000 --reload
```

---

## 5. Test the Flow

1. Open the app at `http://localhost:3000`
2. Navigate to **Settings**
3. In the **Slack** section, click **"Add to Slack"**
4. You should be redirected to Slack's consent screen showing the app name and requested permissions
5. Click **"Allow"**
6. You'll be redirected back to `/auth/slack/callback`, which exchanges the code and redirects to Settings
7. The Slack section should now show **"Connected to [Your Workspace]"** with a channel selector
8. Select the channel you want notifications sent to
9. Go to an issue and click **"Send to Slack"** to verify end-to-end

**Important**: The bot can only post to channels it has been **added to**. After connecting, invite the bot to your target channel:
- In Slack, open the channel
- Type `/invite @Bugster` (or whatever you named your app)
- Or click the channel name > Integrations > Add apps

---

## 6. Customize Appearance (Optional but Recommended)

1. Go to **"Basic Information"** > scroll to **Display Information**
2. Set:
   - **App name**: Bugster
   - **Short description**: e.g. "Automated UX bug detection from PostHog session replays"
   - **App icon**: Upload a 512x512 PNG (your Bugster logo)
   - **Background color**: Pick a brand color (e.g. `#2563EB`)
3. Click **"Save Changes"**

This affects what users see on the OAuth consent screen and in Slack's app directory.

---

## 7. For Production Deployment

When deploying to production:

1. **Add your production callback URL** in the Slack app settings:
   - Go to [api.slack.com/apps](https://api.slack.com/apps), select your app
   - Navigate to **OAuth & Permissions**
   - Add your production URL (e.g. `https://app.yourdomain.com/auth/slack/callback`) to Redirect URLs
2. **Set production env vars** on your server/hosting:
   ```
   SLACK_CLIENT_ID=...
   SLACK_CLIENT_SECRET=...
   SLACK_OAUTH_REDIRECT_URI=https://app.yourdomain.com/auth/slack/callback
   ```
3. Make sure the `SLACK_OAUTH_REDIRECT_URI` exactly matches what's registered in Slack (including trailing slashes)

---

## 8. Optional: Enable Public Distribution

By default, your Slack app can only be installed in the workspace where it was created. To let users from **other** workspaces install it:

1. Go to **"Manage Distribution"** in the sidebar
2. Complete the checklist:
   - Remove any hard-coded workspace IDs
   - Ensure redirect URLs are correct
   - Confirm you have a privacy policy URL (required for distribution)
3. Click **"Activate Public Distribution"**
4. Optionally submit for the [Slack App Directory](https://api.slack.com/start/distributing#directory) review

---

## How It Works (Reference)

```
User clicks "Add to Slack"
  → Frontend requests OAuth URL from backend
  → Backend generates URL with state (project_id + CSRF nonce)
  → User redirected to slack.com/oauth/v2/authorize
  → User approves on Slack
  → Slack redirects to /auth/slack/callback?code=...&state=...
  → Callback page validates state, sends code to backend
  → Backend exchanges code for bot_token via oauth.v2.access
  → Backend fetches available channels via conversations.list
  → Credentials + channels stored in integration_credentials
  → User redirected to Settings showing "Connected"
```

**Bot token**: Unlike Linear, Slack bot tokens do not expire. There is no refresh flow -- the token remains valid until the app is uninstalled from the workspace or the token is explicitly revoked.

**Channel selection**: After connecting, the user picks a channel from a dropdown. The bot must be invited to the channel to post messages. Public channels are listed automatically; private channels only appear if the bot has been invited.

**Disconnect**: Clicking "Disconnect" calls `auth.revoke` on the Slack API to invalidate the bot token, then deletes the integration credentials from the database.

---

## Files Changed

| File | What |
|------|------|
| `backend/app/config.py` | Added `SLACK_CLIENT_ID`, `SLACK_CLIENT_SECRET`, `SLACK_OAUTH_REDIRECT_URI` |
| `backend/app/services/slack_client.py` | Rewritten to use Slack Web API (`chat.postMessage`) with bot token instead of webhooks; added `list_channels()` and `revoke_token()` |
| `backend/app/routers/integrations.py` | Added OAuth endpoints (authorize, callback), Slack code exchange, token revocation on disconnect, updated `send_to_slack` and config helpers |
| `backend/app/workers/replay_processor.py` | Updated `_send_slack_notifications` to use `bot_token` + `channel_id` |
| `frontend/src/lib/api.ts` | Added `getSlackOAuthUrl` and `slackOAuthCallback` API functions |
| `frontend/src/app/auth/slack/callback/page.tsx` | New OAuth callback page |
| `frontend/src/app/dashboard/settings/page.tsx` | Replaced webhook form with OAuth button + channel picker |
| `backend/.env.example` | Added Slack OAuth env var placeholders |
| `.env.example` | Added Slack OAuth env var placeholders |
