import uuid

import httpx
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.project import Project
from app.models.issue import Issue
from app.models.integration import Integration
from app.models.integration_credential import IntegrationCredential
from app.auth import AuthUser, get_current_user
from app.services.linear_client import LinearClient, LinearClientError
from app.services.slack_client import SlackClient

router = APIRouter(prefix="/api/projects/{project_id}/integrations", tags=["integrations"])


class IntegrationSaveRequest(BaseModel):
    config: dict  # {api_key: "...", team_id: "..."} or {webhook_url: "..."}


class IntegrationResponse(BaseModel):
    id: str
    type: str
    config: dict
    created_at: str


class SendToLinearRequest(BaseModel):
    issue_id: str


class SendToSlackRequest(BaseModel):
    issue_id: str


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

    if integration_type not in ("linear", "slack"):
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

    await db.delete(integration)
    await db.commit()
    return {"ok": True}


@router.post("/linear/send")
async def send_to_linear(
    project_id: str,
    req: SendToLinearRequest,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await _verify_project(project_id, user, db)

    # Get integration config
    integration_config = await _get_integration_config(project.id, "linear", db)
    if not integration_config:
        raise HTTPException(status_code=400, detail="Linear integration not configured")
    api_key = str(integration_config.get("api_key", "")).strip()
    team_id = str(integration_config.get("team_id", "")).strip()
    if not api_key:
        raise HTTPException(status_code=400, detail="Linear API key is not configured")
    if not team_id:
        raise HTTPException(status_code=400, detail="Linear team ID is not configured")

    # Get issue
    result = await db.execute(
        select(Issue).where(Issue.id == uuid.UUID(req.issue_id), Issue.project_id == project.id)
    )
    issue = result.scalar_one_or_none()
    if not issue:
        raise HTTPException(status_code=404, detail="Issue not found")

    # Send to Linear
    client = LinearClient(api_key)
    try:
        linear_issue = await client.create_issue(
            team_id=team_id,
            title=f"[{issue.severity.upper()}] {issue.title}",
            description=_format_linear_description(issue),
            priority=_severity_to_linear_priority(issue.severity),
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

    # Save reference
    linear_issue_id = linear_issue.get("id")
    if not linear_issue_id:
        raise HTTPException(
            status_code=502,
            detail="Linear issue creation returned no issue ID",
        )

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

    result = await db.execute(
        select(Issue).where(Issue.id == uuid.UUID(req.issue_id), Issue.project_id == project.id)
    )
    issue = result.scalar_one_or_none()
    if not issue:
        raise HTTPException(status_code=404, detail="Issue not found")

    client = SlackClient(integration_config.get("webhook_url", ""))
    await client.send_issue(issue)

    return {"ok": True}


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
            "has_api_key": bool(config.get("api_key")),
        }
    if integration_type == "slack":
        return {
            "channel": config.get("channel"),
            "auto_notify": bool(config.get("auto_notify")),
            "notify_severities": config.get("notify_severities", ["critical", "high"]),
            "has_webhook_url": bool(config.get("webhook_url")),
        }
    return {}


def _normalize_config(integration_type: str, config: dict) -> dict:
    config = config or {}
    if integration_type == "linear":
        normalized: dict = {}
        if "api_key" in config:
            normalized["api_key"] = config.get("api_key")
        if "team_id" in config:
            normalized["team_id"] = config.get("team_id")
        return normalized
    if integration_type == "slack":
        normalized = {}
        if "webhook_url" in config:
            normalized["webhook_url"] = config.get("webhook_url")
        if "channel" in config:
            normalized["channel"] = config.get("channel")
        if "auto_notify" in config:
            normalized["auto_notify"] = config.get("auto_notify")
        if "notify_severities" in config:
            normalized["notify_severities"] = config.get("notify_severities")
        return normalized
    return {}
