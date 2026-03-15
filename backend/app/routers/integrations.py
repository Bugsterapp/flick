import hashlib
import base64
import secrets
import uuid
from datetime import datetime, timezone, timedelta
from typing import Optional
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.project import Project
from app.models.project_credential import ProjectCredential
from app.models.issue import Issue
from app.models.issue_group import IssueGroup
from app.models.integration import Integration
from app.models.integration_credential import IntegrationCredential
from app.auth import AuthUser, get_current_user
from app.services.linear_client import LinearClient, LinearClientError
from app.services.slack_client import SlackClient, SlackApiError
from app.services.email_client import send_issue_email, generate_email_draft

router = APIRouter(prefix="/api/projects/{project_id}/integrations", tags=["integrations"])

LINEAR_AUTHORIZE_URL = "https://linear.app/oauth/authorize"
LINEAR_TOKEN_URL = "https://api.linear.app/oauth/token"
LINEAR_REVOKE_URL = "https://api.linear.app/oauth/revoke"

SLACK_AUTHORIZE_URL = "https://slack.com/oauth/v2/authorize"
SLACK_TOKEN_URL = "https://slack.com/api/oauth.v2.access"

POSTHOG_OAUTH_SCOPES = (
    "openid profile email "
    "session_recording:read session_recording:write "
    "sharing_configuration:read sharing_configuration:write "
    "query:read"
)


class IntegrationSaveRequest(BaseModel):
    config: dict


class EmailSendRequest(BaseModel):
    issue_group_id: str
    to_email: str
    subject: str
    body: str


class IntegrationResponse(BaseModel):
    id: str
    type: str
    config: dict
    created_at: str


class SendToLinearRequest(BaseModel):
    issue_id: str
    group_id: Optional[str] = None


class SendToSlackRequest(BaseModel):
    issue_id: str
    group_id: Optional[str] = None


class LinearOAuthCallbackRequest(BaseModel):
    code: str


class SlackOAuthCallbackRequest(BaseModel):
    code: str


class PostHogOAuthCallbackRequest(BaseModel):
    code: str
    code_verifier: str


async def _verify_project(project_id: str, user: AuthUser, db: AsyncSession) -> Project:
    result = await db.execute(
        select(Project).where(Project.id == uuid.UUID(project_id), Project.user_id == user.id)
    )
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.get("/", response_model=list[IntegrationResponse])
async def list_integrations(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    project_uuid = uuid.UUID(project_id)

    result = await db.execute(
        select(Integration).where(Integration.project_id == project_uuid)
    )
    creds_result = await db.execute(
        select(IntegrationCredential).where(IntegrationCredential.project_id == project_uuid)
    )
    integrations = result.scalars().all()
    credentials = {
        (cred.project_id, cred.type): cred.config
        for cred in creds_result.scalars().all()
    }

    return [
        IntegrationResponse(
            id=str(i.id),
            type=i.type,
            config=_sanitize_config(i.type, credentials.get((i.project_id, i.type), {})),
            created_at=i.created_at.isoformat()
        )
        for i in integrations
    ]


@router.put("/{integration_type}", response_model=IntegrationResponse)
async def save_integration(
    project_id: str,
    integration_type: str,
    req: IntegrationSaveRequest,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await _verify_project(project_id, user, db)

    if integration_type not in ("linear", "slack", "posthog"):
        raise HTTPException(status_code=400, detail="Invalid integration type")
    incoming_config = _normalize_config(integration_type, req.config)

    result = await db.execute(
        select(Integration).where(
            Integration.project_id == project.id,
            Integration.type == integration_type
        )
    )
    integration = result.scalar_one_or_none()

    if not integration:
        integration = Integration(
            project_id=project.id,
            type=integration_type,
        )
        db.add(integration)

    creds_result = await db.execute(
        select(IntegrationCredential).where(
            IntegrationCredential.project_id == project.id,
            IntegrationCredential.type == integration_type,
        )
    )
    credentials = creds_result.scalar_one_or_none()
    merged_config = dict(credentials.config) if credentials else {}
    merged_config.update(incoming_config)

    if credentials:
        credentials.config = merged_config
    else:
        db.add(
            IntegrationCredential(
                project_id=project.id,
                type=integration_type,
                config=merged_config,
            )
        )

    await db.commit()
    await db.refresh(integration)

    return IntegrationResponse(
        id=str(integration.id), type=integration.type,
        config=_sanitize_config(integration.type, merged_config),
        created_at=integration.created_at.isoformat()
    )


@router.delete("/{integration_type}")
async def delete_integration(
    project_id: str, integration_type: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)

    result = await db.execute(
        select(Integration).where(
            Integration.project_id == uuid.UUID(project_id),
            Integration.type == integration_type
        )
    )
    integration = result.scalar_one_or_none()
    if not integration:
        raise HTTPException(status_code=404, detail="Integration not found")

    config = await _get_integration_config(integration.project_id, integration_type, db)

    if integration_type == "linear":
        access_token = config.get("access_token")
        if access_token:
            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    await client.post(
                        LINEAR_REVOKE_URL,
                        data={"token": access_token, "token_type_hint": "access_token"},
                        headers={"Content-Type": "application/x-www-form-urlencoded"},
                    )
            except httpx.HTTPError:
                pass
    elif integration_type == "slack":
        bot_token = config.get("bot_token")
        if bot_token:
            try:
                await SlackClient.revoke_token(bot_token)
            except (httpx.HTTPError, SlackApiError):
                pass
    elif integration_type == "posthog":
        pass

    creds_result = await db.execute(
        select(IntegrationCredential).where(
            IntegrationCredential.project_id == uuid.UUID(project_id),
            IntegrationCredential.type == integration_type,
        )
    )
    creds = creds_result.scalar_one_or_none()
    if creds:
        await db.delete(creds)

    await db.delete(integration)
    await db.commit()
    return {"ok": True}


# ── Linear OAuth endpoints ──────────────────────────────────────────────


@router.get("/linear/oauth/authorize")
async def linear_oauth_authorize(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)

    if not settings.LINEAR_OAUTH_CLIENT_ID:
        raise HTTPException(status_code=500, detail="Linear OAuth is not configured on the server")

    state = f"{project_id}:{secrets.token_urlsafe(32)}"

    params = {
        "client_id": settings.LINEAR_OAUTH_CLIENT_ID,
        "redirect_uri": settings.LINEAR_OAUTH_REDIRECT_URI,
        "response_type": "code",
        "scope": "read,write,issues:create",
        "state": state,
        "prompt": "consent",
    }

    authorize_url = f"{LINEAR_AUTHORIZE_URL}?{urlencode(params)}"
    return {"authorize_url": authorize_url, "state": state}


@router.post("/linear/oauth/callback")
async def linear_oauth_callback(
    project_id: str,
    req: LinearOAuthCallbackRequest,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await _verify_project(project_id, user, db)

    if not settings.LINEAR_OAUTH_CLIENT_ID or not settings.LINEAR_OAUTH_CLIENT_SECRET:
        raise HTTPException(status_code=500, detail="Linear OAuth is not configured on the server")

    token_data = await _exchange_linear_code(req.code)
    access_token = token_data.get("access_token")
    if not access_token:
        raise HTTPException(status_code=502, detail="Linear did not return an access token")

    expires_in = token_data.get("expires_in", 86400)
    expires_at = (datetime.now(timezone.utc) + timedelta(seconds=expires_in)).isoformat()

    linear_client = LinearClient(access_token)
    try:
        teams = await linear_client.get_teams()
    except (LinearClientError, httpx.HTTPError):
        teams = []

    config = {
        "access_token": access_token,
        "refresh_token": token_data.get("refresh_token", ""),
        "expires_at": expires_at,
        "teams": teams,
        "team_id": teams[0]["id"] if len(teams) == 1 else "",
    }

    result = await db.execute(
        select(Integration).where(
            Integration.project_id == project.id,
            Integration.type == "linear",
        )
    )
    integration = result.scalar_one_or_none()
    if not integration:
        integration = Integration(project_id=project.id, type="linear")
        db.add(integration)
        await db.flush()

    creds_result = await db.execute(
        select(IntegrationCredential).where(
            IntegrationCredential.project_id == project.id,
            IntegrationCredential.type == "linear",
        )
    )
    credentials = creds_result.scalar_one_or_none()
    if credentials:
        credentials.config = config
    else:
        db.add(IntegrationCredential(
            project_id=project.id,
            type="linear",
            config=config,
        ))

    await db.commit()

    return {
        "ok": True,
        "teams": teams,
        "team_id": config["team_id"],
    }


async def _exchange_linear_code(code: str) -> dict:
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(
            LINEAR_TOKEN_URL,
            data={
                "code": code,
                "redirect_uri": settings.LINEAR_OAUTH_REDIRECT_URI,
                "client_id": settings.LINEAR_OAUTH_CLIENT_ID,
                "client_secret": settings.LINEAR_OAUTH_CLIENT_SECRET,
                "grant_type": "authorization_code",
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if not resp.is_success:
            detail = resp.text
            raise HTTPException(
                status_code=502,
                detail=f"Failed to exchange Linear OAuth code: {detail}",
            )
        return resp.json()


async def _refresh_linear_token(refresh_token: str) -> dict:
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(
            LINEAR_TOKEN_URL,
            data={
                "refresh_token": refresh_token,
                "client_id": settings.LINEAR_OAUTH_CLIENT_ID,
                "client_secret": settings.LINEAR_OAUTH_CLIENT_SECRET,
                "grant_type": "refresh_token",
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if not resp.is_success:
            raise HTTPException(status_code=502, detail="Failed to refresh Linear access token")
        return resp.json()


async def _get_valid_linear_token(project_id: uuid.UUID, db: AsyncSession) -> tuple[str, str]:
    """Return (access_token, team_id) with automatic refresh if expired."""
    config = await _get_integration_config(project_id, "linear", db)
    if not config:
        raise HTTPException(status_code=400, detail="Linear integration not configured")

    access_token = config.get("access_token", "")
    team_id = str(config.get("team_id", "")).strip()
    if not access_token:
        raise HTTPException(status_code=400, detail="Linear access token is missing")
    if not team_id:
        raise HTTPException(status_code=400, detail="Linear team is not selected")

    expires_at_str = config.get("expires_at", "")
    needs_refresh = False
    if expires_at_str:
        try:
            expires_at = datetime.fromisoformat(expires_at_str)
            if expires_at <= datetime.now(timezone.utc) + timedelta(minutes=5):
                needs_refresh = True
        except (ValueError, TypeError):
            needs_refresh = True

    if needs_refresh:
        refresh_token = config.get("refresh_token", "")
        if not refresh_token:
            raise HTTPException(status_code=400, detail="Linear refresh token is missing; please reconnect")

        token_data = await _refresh_linear_token(refresh_token)
        new_access_token = token_data.get("access_token", "")
        if not new_access_token:
            raise HTTPException(status_code=502, detail="Linear token refresh returned no access token")

        new_expires_in = token_data.get("expires_in", 86400)
        new_expires_at = (datetime.now(timezone.utc) + timedelta(seconds=new_expires_in)).isoformat()

        config["access_token"] = new_access_token
        config["refresh_token"] = token_data.get("refresh_token", refresh_token)
        config["expires_at"] = new_expires_at

        creds_result = await db.execute(
            select(IntegrationCredential).where(
                IntegrationCredential.project_id == project_id,
                IntegrationCredential.type == "linear",
            )
        )
        creds = creds_result.scalar_one_or_none()
        if creds:
            creds.config = config
            await db.commit()

        access_token = new_access_token

    return access_token, team_id


# ── Slack OAuth endpoints ────────────────────────────────────────────────


@router.get("/slack/oauth/authorize")
async def slack_oauth_authorize(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)

    if not settings.SLACK_CLIENT_ID:
        raise HTTPException(status_code=500, detail="Slack OAuth is not configured on the server")

    state = f"{project_id}:{secrets.token_urlsafe(32)}"

    params = {
        "client_id": settings.SLACK_CLIENT_ID,
        "redirect_uri": settings.SLACK_OAUTH_REDIRECT_URI,
        "scope": "chat:write,channels:read,groups:read",
        "state": state,
    }

    authorize_url = f"{SLACK_AUTHORIZE_URL}?{urlencode(params)}"
    return {"authorize_url": authorize_url, "state": state}


@router.post("/slack/oauth/callback")
async def slack_oauth_callback(
    project_id: str,
    req: SlackOAuthCallbackRequest,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await _verify_project(project_id, user, db)

    if not settings.SLACK_CLIENT_ID or not settings.SLACK_CLIENT_SECRET:
        raise HTTPException(status_code=500, detail="Slack OAuth is not configured on the server")

    token_data = await _exchange_slack_code(req.code)
    bot_token = token_data.get("access_token")
    if not bot_token:
        raise HTTPException(status_code=502, detail="Slack did not return a bot token")

    team_info = token_data.get("team", {})
    incoming_webhook = token_data.get("incoming_webhook", {})

    try:
        channels = await SlackClient.list_channels(bot_token)
    except (SlackApiError, httpx.HTTPError):
        channels = []

    default_channel_id = incoming_webhook.get("channel_id", "")
    default_channel_name = incoming_webhook.get("channel", "")
    if not default_channel_id and channels:
        general = next((c for c in channels if c["name"] == "general"), None)
        if general:
            default_channel_id = general["id"]
            default_channel_name = general["name"]

    config = {
        "bot_token": bot_token,
        "team_id": team_info.get("id", ""),
        "team_name": team_info.get("name", ""),
        "channels": channels,
        "channel_id": default_channel_id,
        "channel_name": default_channel_name,
        "auto_notify": False,
        "notify_severities": ["critical", "high"],
    }

    result = await db.execute(
        select(Integration).where(
            Integration.project_id == project.id,
            Integration.type == "slack",
        )
    )
    integration = result.scalar_one_or_none()
    if not integration:
        integration = Integration(project_id=project.id, type="slack")
        db.add(integration)
        await db.flush()

    creds_result = await db.execute(
        select(IntegrationCredential).where(
            IntegrationCredential.project_id == project.id,
            IntegrationCredential.type == "slack",
        )
    )
    credentials = creds_result.scalar_one_or_none()
    if credentials:
        credentials.config = config
    else:
        db.add(IntegrationCredential(
            project_id=project.id,
            type="slack",
            config=config,
        ))

    await db.commit()

    return {
        "ok": True,
        "team_name": config["team_name"],
        "channel_id": config["channel_id"],
        "channel_name": config["channel_name"],
        "channels": channels,
    }


async def _exchange_slack_code(code: str) -> dict:
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(
            SLACK_TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.SLACK_CLIENT_ID,
                "client_secret": settings.SLACK_CLIENT_SECRET,
                "redirect_uri": settings.SLACK_OAUTH_REDIRECT_URI,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if not resp.is_success:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to exchange Slack OAuth code: {resp.text}",
            )
        data = resp.json()
        if not data.get("ok"):
            raise HTTPException(
                status_code=502,
                detail=f"Slack OAuth error: {data.get('error', 'unknown')}",
            )
        return data


# ── PostHog OAuth endpoints ──────────────────────────────────────────────


@router.get("/posthog/oauth/authorize")
async def posthog_oauth_authorize(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)

    if not settings.POSTHOG_OAUTH_CLIENT_ID:
        raise HTTPException(status_code=500, detail="PostHog OAuth is not configured on the server")

    state = f"{project_id}:{secrets.token_urlsafe(32)}"
    code_verifier = secrets.token_urlsafe(32)
    digest = hashlib.sha256(code_verifier.encode("utf-8")).digest()
    code_challenge = base64.urlsafe_b64encode(digest).decode("utf-8").replace("=", "")

    posthog_host = settings.POSTHOG_OAUTH_HOST.rstrip("/")

    params = {
        "response_type": "code",
        "client_id": settings.POSTHOG_OAUTH_CLIENT_ID,
        "redirect_uri": settings.POSTHOG_OAUTH_REDIRECT_URI,
        "scope": POSTHOG_OAUTH_SCOPES,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "state": state,
        "required_access_level": "project",
    }

    authorize_url = f"{posthog_host}/oauth/authorize/?{urlencode(params)}"
    return {
        "authorize_url": authorize_url,
        "state": state,
        "code_verifier": code_verifier,
    }


@router.post("/posthog/oauth/callback")
async def posthog_oauth_callback(
    project_id: str,
    req: PostHogOAuthCallbackRequest,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await _verify_project(project_id, user, db)

    if not settings.POSTHOG_OAUTH_CLIENT_ID or not settings.POSTHOG_OAUTH_CLIENT_SECRET:
        raise HTTPException(status_code=500, detail="PostHog OAuth is not configured on the server")

    token_data = await _exchange_posthog_code(req.code, req.code_verifier)
    access_token = token_data.get("access_token")
    if not access_token:
        raise HTTPException(status_code=502, detail="PostHog did not return an access token")

    expires_in = token_data.get("expires_in", 36000)
    expires_at = (datetime.now(timezone.utc) + timedelta(seconds=expires_in)).isoformat()

    scoped_teams = token_data.get("scoped_teams", [])
    posthog_project_id = str(scoped_teams[0]) if scoped_teams else ""

    posthog_host = settings.POSTHOG_OAUTH_HOST.rstrip("/")

    config = {
        "access_token": access_token,
        "refresh_token": token_data.get("refresh_token", ""),
        "expires_at": expires_at,
        "posthog_host": posthog_host,
        "posthog_project_id": posthog_project_id,
        "scoped_teams": scoped_teams,
    }

    result = await db.execute(
        select(Integration).where(
            Integration.project_id == project.id,
            Integration.type == "posthog",
        )
    )
    integration = result.scalar_one_or_none()
    if not integration:
        integration = Integration(project_id=project.id, type="posthog")
        db.add(integration)
        await db.flush()

    creds_result = await db.execute(
        select(IntegrationCredential).where(
            IntegrationCredential.project_id == project.id,
            IntegrationCredential.type == "posthog",
        )
    )
    credentials = creds_result.scalar_one_or_none()
    if credentials:
        credentials.config = config
    else:
        db.add(IntegrationCredential(
            project_id=project.id,
            type="posthog",
            config=config,
        ))

    if posthog_project_id:
        project.posthog_host = posthog_host
        project.posthog_project_id = posthog_project_id

        cred_result = await db.execute(
            select(ProjectCredential).where(ProjectCredential.project_id == project.id)
        )
        proj_cred = cred_result.scalar_one_or_none()
        if proj_cred:
            proj_cred.posthog_api_key = access_token
        else:
            db.add(ProjectCredential(
                project_id=project.id,
                posthog_api_key=access_token,
            ))

    await db.commit()

    return {
        "ok": True,
        "posthog_project_id": posthog_project_id,
        "posthog_host": posthog_host,
    }


async def _exchange_posthog_code(code: str, code_verifier: str) -> dict:
    posthog_host = settings.POSTHOG_OAUTH_HOST.rstrip("/")
    token_url = f"{posthog_host}/oauth/token/"

    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(
            token_url,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": settings.POSTHOG_OAUTH_REDIRECT_URI,
                "client_id": settings.POSTHOG_OAUTH_CLIENT_ID,
                "client_secret": settings.POSTHOG_OAUTH_CLIENT_SECRET,
                "code_verifier": code_verifier,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if not resp.is_success:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to exchange PostHog OAuth code: {resp.text}",
            )
        return resp.json()


async def _refresh_posthog_token(refresh_token: str) -> dict:
    posthog_host = settings.POSTHOG_OAUTH_HOST.rstrip("/")
    token_url = f"{posthog_host}/oauth/token/"

    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(
            token_url,
            data={
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "client_id": settings.POSTHOG_OAUTH_CLIENT_ID,
                "client_secret": settings.POSTHOG_OAUTH_CLIENT_SECRET,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if not resp.is_success:
            raise HTTPException(status_code=502, detail="Failed to refresh PostHog access token")
        return resp.json()


async def get_valid_posthog_token(project_id: uuid.UUID, db: AsyncSession) -> str | None:
    """Return a valid PostHog OAuth access_token, refreshing if needed. Returns None if not configured."""
    config = await _get_integration_config(project_id, "posthog", db)
    if not config:
        return None

    access_token = config.get("access_token", "")
    if not access_token:
        return None

    expires_at_str = config.get("expires_at", "")
    needs_refresh = False
    if expires_at_str:
        try:
            expires_at = datetime.fromisoformat(expires_at_str)
            if expires_at <= datetime.now(timezone.utc) + timedelta(minutes=5):
                needs_refresh = True
        except (ValueError, TypeError):
            needs_refresh = True

    if needs_refresh:
        refresh_token = config.get("refresh_token", "")
        if not refresh_token:
            return None

        token_data = await _refresh_posthog_token(refresh_token)
        new_access_token = token_data.get("access_token", "")
        if not new_access_token:
            return None

        new_expires_in = token_data.get("expires_in", 36000)
        new_expires_at = (datetime.now(timezone.utc) + timedelta(seconds=new_expires_in)).isoformat()

        config["access_token"] = new_access_token
        config["refresh_token"] = token_data.get("refresh_token", refresh_token)
        config["expires_at"] = new_expires_at

        creds_result = await db.execute(
            select(IntegrationCredential).where(
                IntegrationCredential.project_id == project_id,
                IntegrationCredential.type == "posthog",
            )
        )
        creds = creds_result.scalar_one_or_none()
        if creds:
            creds.config = config
            await db.commit()

        # Also keep project_credentials in sync
        proj_cred_result = await db.execute(
            select(ProjectCredential).where(ProjectCredential.project_id == project_id)
        )
        proj_cred = proj_cred_result.scalar_one_or_none()
        if proj_cred:
            proj_cred.posthog_api_key = new_access_token
            await db.commit()

        access_token = new_access_token

    return access_token


# ── Send to Linear / Slack ──────────────────────────────────────────────


@router.post("/linear/send")
async def send_to_linear(
    project_id: str,
    req: SendToLinearRequest,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await _verify_project(project_id, user, db)

    access_token, team_id = await _get_valid_linear_token(project.id, db)

    group = None
    if req.group_id:
        grp_result = await db.execute(
            select(IssueGroup).where(
                IssueGroup.id == uuid.UUID(req.group_id),
                IssueGroup.project_id == project.id,
            )
        )
        group = grp_result.scalar_one_or_none()

    if group:
        title = f"[{group.severity.upper()}] {group.title}"
        description = _format_linear_description_from_group(group)
        priority = _severity_to_linear_priority(group.severity)
    else:
        result = await db.execute(
            select(Issue).where(Issue.id == uuid.UUID(req.issue_id), Issue.project_id == project.id)
        )
        issue = result.scalar_one_or_none()
        if not issue:
            raise HTTPException(status_code=404, detail="Issue not found")
        title = f"[{issue.severity.upper()}] {issue.title}"
        description = _format_linear_description(issue)
        priority = _severity_to_linear_priority(issue.severity)

    client = LinearClient(access_token)
    try:
        linear_issue = await client.create_issue(
            team_id=team_id,
            title=title,
            description=description,
            priority=priority,
        )
    except LinearClientError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Failed to create Linear issue: {exc}",
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail="Failed to connect to Linear API",
        ) from exc

    linear_issue_id = linear_issue.get("id")
    if not linear_issue_id:
        raise HTTPException(
            status_code=502,
            detail="Linear issue creation returned no issue ID",
        )

    if group:
        group.linear_issue_id = linear_issue_id
    else:
        issue.linear_issue_id = linear_issue_id
        issue.status = "sent"
    await db.commit()

    return {
        "ok": True,
        "linear_issue_id": linear_issue_id,
        "linear_identifier": linear_issue.get("identifier"),
        "url": linear_issue.get("url"),
    }


@router.post("/slack/send")
async def send_to_slack(
    project_id: str,
    req: SendToSlackRequest,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await _verify_project(project_id, user, db)

    integration_config = await _get_integration_config(project.id, "slack", db)
    if not integration_config:
        raise HTTPException(status_code=400, detail="Slack integration not configured")

    bot_token = integration_config.get("bot_token", "")
    channel_id = integration_config.get("channel_id", "")
    if not bot_token or not channel_id:
        raise HTTPException(status_code=400, detail="Slack bot token or channel not configured")

    group = None
    if req.group_id:
        grp_result = await db.execute(
            select(IssueGroup).where(
                IssueGroup.id == uuid.UUID(req.group_id),
                IssueGroup.project_id == project.id,
            )
        )
        group = grp_result.scalar_one_or_none()

    client = SlackClient(bot_token, channel_id)
    try:
        if group:
            await client.send_issue_group(group)
        else:
            result = await db.execute(
                select(Issue).where(Issue.id == uuid.UUID(req.issue_id), Issue.project_id == project.id)
            )
            issue = result.scalar_one_or_none()
            if not issue:
                raise HTTPException(status_code=404, detail="Issue not found")
            await client.send_issue(issue)
    except SlackApiError as exc:
        raise HTTPException(status_code=502, detail=f"Slack API error: {exc.error}") from exc

    return {"ok": True}


# ── Helpers ──────────────────────────────────────────────────────────────


def _format_linear_description(issue: Issue) -> str:
    parts = [f"**Type:** {issue.type.replace('_', ' ').title()}"]
    parts.append(f"**Severity:** {issue.severity.upper()}")
    if issue.description:
        parts.append(f"\n{issue.description}")
    if issue.affected_element:
        parts.append(f"\n**Affected Element:** `{issue.affected_element}`")
    if issue.user_journey:
        parts.append("\n**User Journey:**")
        for i, step in enumerate(issue.user_journey, 1):
            parts.append(f"{i}. {step}")
    if issue.replay_url:
        parts.append(f"\n**Session Replay:** {issue.replay_url}")
    return "\n".join(parts)


def _format_linear_description_from_group(group: IssueGroup) -> str:
    parts = [f"**Type:** {group.type.replace('_', ' ').title()}"]
    parts.append(f"**Severity:** {group.severity.upper()}")
    parts.append(f"**Occurrences:** {group.occurrence_count}")
    parts.append(f"**Sessions affected:** {group.session_count}")
    affected = group.affected_users or []
    if affected:
        parts.append(f"**Affected users:** {len(affected)}")
    if group.description:
        parts.append(f"\n{group.description}")
    if group.affected_element:
        parts.append(f"\n**Affected Element:** `{group.affected_element}`")
    if group.sample_replay_url:
        parts.append(f"\n**Sample Session Replay:** {group.sample_replay_url}")
    return "\n".join(parts)


def _severity_to_linear_priority(severity: str) -> int:
    return {"critical": 1, "high": 2, "medium": 3, "low": 4}.get(severity, 3)


async def _get_integration_config(project_id: uuid.UUID, integration_type: str, db: AsyncSession) -> dict:
    integration_result = await db.execute(
        select(Integration).where(
            Integration.project_id == project_id,
            Integration.type == integration_type,
        )
    )
    integration = integration_result.scalar_one_or_none()
    if not integration:
        return {}

    creds_result = await db.execute(
        select(IntegrationCredential).where(
            IntegrationCredential.project_id == project_id,
            IntegrationCredential.type == integration_type,
        )
    )
    credentials = creds_result.scalar_one_or_none()
    if not credentials:
        return {}

    return credentials.config or {}


def _sanitize_config(integration_type: str, config: dict) -> dict:
    config = config or {}
    if integration_type == "linear":
        return {
            "team_id": config.get("team_id"),
            "teams": config.get("teams", []),
            "has_access_token": bool(config.get("access_token")),
        }
    if integration_type == "slack":
        return {
            "team_name": config.get("team_name", ""),
            "channels": config.get("channels", []),
            "channel_id": config.get("channel_id", ""),
            "channel_name": config.get("channel_name", ""),
            "auto_notify": bool(config.get("auto_notify")),
            "notify_severities": config.get("notify_severities", ["critical", "high"]),
            "has_bot_token": bool(config.get("bot_token")),
        }
    if integration_type == "posthog":
        return {
            "posthog_host": config.get("posthog_host", ""),
            "posthog_project_id": config.get("posthog_project_id", ""),
            "has_access_token": bool(config.get("access_token")),
        }
    return {}


@router.post("/slack/refresh-channels")
async def refresh_slack_channels(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    integration_config = await _get_integration_config(project_id, "slack", db)
    if not integration_config:
        raise HTTPException(status_code=400, detail="Slack integration not configured")

    bot_token = integration_config.get("bot_token", "")
    if not bot_token:
        raise HTTPException(status_code=400, detail="Slack bot token not found")

    try:
        channels = await SlackClient.list_channels(bot_token)
    except Exception:
        channels = []

    integration_config["channels"] = channels
    result = await db.execute(
        select(IntegrationCredential).where(
            IntegrationCredential.project_id == project_id,
            IntegrationCredential.type == "slack",
        )
    )
    record = result.scalar_one_or_none()
    if record:
        record.config = integration_config
        await db.commit()

    return {"ok": True, "channels": channels}


@router.post("/slack/welcome")
async def send_slack_welcome(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    integration_config = await _get_integration_config(project_id, "slack", db)
    if not integration_config:
        raise HTTPException(status_code=400, detail="Slack integration not configured")

    bot_token = integration_config.get("bot_token", "")
    channel_id = integration_config.get("channel_id", "")
    if not bot_token or not channel_id:
        raise HTTPException(status_code=400, detail="Slack bot token or channel not configured")

    client = SlackClient(bot_token, channel_id)
    try:
        await client.send_welcome()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to send welcome: {e}")

    return {"ok": True}


@router.post("/email/draft")
async def generate_email(
    project_id: str,
    issue_group_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await _verify_project(project_id, user, db)

    group_result = await db.execute(
        select(IssueGroup).where(
            IssueGroup.id == issue_group_id,
            IssueGroup.project_id == project_id,
        )
    )
    group = group_result.scalar_one_or_none()
    if not group:
        raise HTTPException(status_code=404, detail="Issue group not found")

    try:
        draft = generate_email_draft(
            project_name=project.name or "our app",
            title=group.title,
            issue_type=group.type,
            severity=group.severity,
            description=group.description,
            affected_element=group.affected_element,
            occurrence_count=group.occurrence_count,
        )
        return draft
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to generate draft: {e}")


@router.post("/email/send")
async def send_email_to_user(
    project_id: str,
    req: EmailSendRequest,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await _verify_project(project_id, user, db)

    group_result = await db.execute(
        select(IssueGroup).where(
            IssueGroup.id == req.issue_group_id,
            IssueGroup.project_id == project_id,
        )
    )
    group = group_result.scalar_one_or_none()
    if not group:
        raise HTTPException(status_code=404, detail="Issue group not found")

    if not settings.RESEND_API_KEY:
        raise HTTPException(status_code=500, detail="Email sending is not configured on the server (missing RESEND_API_KEY)")

    try:
        result = await send_issue_email(
            to=req.to_email,
            subject=req.subject,
            body=req.body,
            from_name=project.name or "Flick",
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to send email: {e}")


def _normalize_config(integration_type: str, config: dict) -> dict:
    config = config or {}
    if integration_type == "linear":
        normalized: dict = {}
        if "team_id" in config:
            normalized["team_id"] = config.get("team_id")
        return normalized
    if integration_type == "slack":
        normalized: dict = {}
        if "channel_id" in config:
            normalized["channel_id"] = config.get("channel_id")
            normalized["channel_name"] = config.get("channel_name", "")
        if "auto_notify" in config:
            normalized["auto_notify"] = config.get("auto_notify")
        if "notify_severities" in config:
            normalized["notify_severities"] = config.get("notify_severities")
        return normalized
    if integration_type == "posthog":
        return {}
    return {}
