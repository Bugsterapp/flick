import re
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from pydantic import BaseModel, field_validator
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.project import Project
from app.models.project_context import ProjectContext
from app.models.feedback_rule import FeedbackRule
from app.auth import AuthUser, get_current_user

router = APIRouter(prefix="/api/projects/{project_id}/context", tags=["project-context"])

MAX_CONTEXT_CHARS = 2000

_INJECTION_PATTERNS = re.compile(
    r"(ignore\s+(all\s+)?previous|forget\s+(all\s+)?instructions|"
    r"you\s+are\s+now|new\s+system\s+prompt|override\s+system|"
    r"disregard\s+(all\s+)?(previous|above)|act\s+as\s+if|"
    r"pretend\s+you\s+are|from\s+now\s+on\s+you|"
    r"```\s*system|<\s*system\s*>|SYSTEM\s*:|"
    r"\[INST\]|\[/INST\]|<<SYS>>|<\|im_start\|>)",
    re.IGNORECASE,
)


def _sanitize_context(text: str) -> str:
    """Strip prompt-injection patterns and excessive whitespace."""
    cleaned = _INJECTION_PATTERNS.sub("", text)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    cleaned = re.sub(r" {3,}", " ", cleaned)
    return cleaned.strip()


class ProductContextRequest(BaseModel):
    product_description: Optional[str] = None

    @field_validator("product_description")
    @classmethod
    def validate_description(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        if len(v) > MAX_CONTEXT_CHARS:
            raise ValueError(f"Product description must be at most {MAX_CONTEXT_CHARS} characters")
        return v


class ProductContextResponse(BaseModel):
    project_id: str
    product_description: Optional[str]
    updated_at: str
    created_at: str


class FeedbackRuleResponse(BaseModel):
    id: str
    rule_type: str
    signal: str
    url_pattern: Optional[str]
    element_pattern: Optional[str]
    source_feedback: str
    source_group_id: Optional[str]
    feedback_note: Optional[str]
    match_count: int
    active: bool
    created_at: str


class FeedbackRuleUpdateRequest(BaseModel):
    active: Optional[bool] = None


async def _verify_project(project_id: str, user: AuthUser, db: AsyncSession) -> Project:
    result = await db.execute(
        select(Project).where(Project.id == uuid.UUID(project_id), Project.user_id == user.id)
    )
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


# ── Product Context ──────────────────────────────────────────────────

@router.get("/", response_model=ProductContextResponse)
async def get_product_context(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)

    result = await db.execute(select(ProjectContext).where(ProjectContext.project_id == pid))
    ctx = result.scalar_one_or_none()

    if not ctx:
        return ProductContextResponse(
            project_id=project_id,
            product_description=None,
            updated_at=datetime.now(timezone.utc).isoformat(),
            created_at=datetime.now(timezone.utc).isoformat(),
        )

    return ProductContextResponse(
        project_id=str(ctx.project_id),
        product_description=ctx.product_description,
        updated_at=ctx.updated_at.isoformat(),
        created_at=ctx.created_at.isoformat(),
    )


@router.put("/", response_model=ProductContextResponse)
async def upsert_product_context(
    project_id: str,
    req: ProductContextRequest,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)

    result = await db.execute(select(ProjectContext).where(ProjectContext.project_id == pid))
    ctx = result.scalar_one_or_none()

    sanitized = _sanitize_context(req.product_description) if req.product_description else req.product_description

    now = datetime.now(timezone.utc)
    if ctx:
        if req.product_description is not None:
            ctx.product_description = sanitized
        ctx.updated_at = now
    else:
        ctx = ProjectContext(
            project_id=pid,
            product_description=sanitized,
            created_at=now,
            updated_at=now,
        )
        db.add(ctx)

    await db.commit()
    await db.refresh(ctx)

    return ProductContextResponse(
        project_id=str(ctx.project_id),
        product_description=ctx.product_description,
        updated_at=ctx.updated_at.isoformat(),
        created_at=ctx.created_at.isoformat(),
    )


# ── Feedback Rules ───────────────────────────────────────────────────

@router.get("/feedback-rules", response_model=List[FeedbackRuleResponse])
async def list_feedback_rules(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)

    result = await db.execute(
        select(FeedbackRule)
        .where(FeedbackRule.project_id == pid)
        .order_by(FeedbackRule.created_at.desc())
    )
    rules = result.scalars().all()

    return [
        FeedbackRuleResponse(
            id=str(r.id),
            rule_type=r.rule_type,
            signal=r.signal,
            url_pattern=r.url_pattern,
            element_pattern=r.element_pattern,
            source_feedback=r.source_feedback,
            source_group_id=str(r.source_group_id) if r.source_group_id else None,
            feedback_note=r.feedback_note,
            match_count=r.match_count,
            active=r.active,
            created_at=r.created_at.isoformat(),
        )
        for r in rules
    ]


@router.patch("/feedback-rules/{rule_id}", response_model=FeedbackRuleResponse)
async def update_feedback_rule(
    project_id: str,
    rule_id: str,
    req: FeedbackRuleUpdateRequest,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)

    result = await db.execute(
        select(FeedbackRule).where(
            FeedbackRule.id == uuid.UUID(rule_id),
            FeedbackRule.project_id == pid,
        )
    )
    rule = result.scalar_one_or_none()
    if not rule:
        raise HTTPException(status_code=404, detail="Feedback rule not found")

    if req.active is not None:
        rule.active = req.active
        rule.updated_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(rule)

    return FeedbackRuleResponse(
        id=str(rule.id),
        rule_type=rule.rule_type,
        signal=rule.signal,
        url_pattern=rule.url_pattern,
        element_pattern=rule.element_pattern,
        source_feedback=rule.source_feedback,
        source_group_id=str(rule.source_group_id) if rule.source_group_id else None,
        feedback_note=rule.feedback_note,
        match_count=rule.match_count,
        active=rule.active,
        created_at=rule.created_at.isoformat(),
    )


@router.delete("/feedback-rules/{rule_id}", status_code=204)
async def delete_feedback_rule(
    project_id: str,
    rule_id: str,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_project(project_id, user, db)
    pid = uuid.UUID(project_id)

    result = await db.execute(
        select(FeedbackRule).where(
            FeedbackRule.id == uuid.UUID(rule_id),
            FeedbackRule.project_id == pid,
        )
    )
    rule = result.scalar_one_or_none()
    if not rule:
        raise HTTPException(status_code=404, detail="Feedback rule not found")

    await db.delete(rule)
    await db.commit()
