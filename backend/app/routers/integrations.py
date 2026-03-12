import uuid

import httpx
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.user import User
from app.models.project import Project
from app.models.issue import Issue
from app.models.integration import Integration
from app.auth import get_current_user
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


async def _verify_project(project_id: str, user: User, db: AsyncSession) -> Project:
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
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)

    result = await db.execute(
        select(Integration).where(Integration.project_id == uuid.UUID(project_id))
    )
    integrations = result.scalars().all()

    return [
        IntegrationResponse(
            id=str(i.id), type=i.type, config=i.config,
            created_at=i.created_at.isoformat()
        )
        for i in integrations
    ]


@router.put("/{integration_type}", response_model=IntegrationResponse)
async def save_integration(
    project_id: str,
    integration_type: str,
    req: IntegrationSaveRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await _verify_project(project_id, user, db)

    if integration_type not in ("linear", "slack"):
        raise HTTPException(status_code=400, detail="Invalid integration type")

    result = await db.execute(
        select(Integration).where(
            Integration.project_id == project.id,
            Integration.type == integration_type
        )
    )
    integration = result.scalar_one_or_none()

    if integration:
        integration.config = req.config
    else:
        integration = Integration(
            project_id=project.id,
            type=integration_type,
            config=req.config,
        )
        db.add(integration)

    await db.commit()
    await db.refresh(integration)

    return IntegrationResponse(
        id=str(integration.id), type=integration.type,
        config=integration.config, created_at=integration.created_at.isoformat()
    )


@router.delete("/{integration_type}")
async def delete_integration(
    project_id: str, integration_type: str,
    user: User = Depends(get_current_user),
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
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await _verify_project(project_id, user, db)

    # Get integration config
    result = await db.execute(
        select(Integration).where(
            Integration.project_id == project.id,
            Integration.type == "linear"
        )
    )
    integration = result.scalar_one_or_none()
    if not integration:
        raise HTTPException(status_code=400, detail="Linear integration not configured")
    api_key = str(integration.config.get("api_key", "")).strip()
    team_id = str(integration.config.get("team_id", "")).strip()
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
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await _verify_project(project_id, user, db)

    result = await db.execute(
        select(Integration).where(
            Integration.project_id == project.id,
            Integration.type == "slack"
        )
    )
    integration = result.scalar_one_or_none()
    if not integration:
        raise HTTPException(status_code=400, detail="Slack integration not configured")

    result = await db.execute(
        select(Issue).where(Issue.id == uuid.UUID(req.issue_id), Issue.project_id == project.id)
    )
    issue = result.scalar_one_or_none()
    if not issue:
        raise HTTPException(status_code=404, detail="Issue not found")

    client = SlackClient(integration.config.get("webhook_url", ""))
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
