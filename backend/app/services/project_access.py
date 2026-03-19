import uuid
from typing import TYPE_CHECKING

from fastapi import HTTPException, status
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.project_access import ProjectAccess

if TYPE_CHECKING:
    from app.auth import AuthUser


def normalize_project_member_email(email: str) -> str:
    normalized = email.strip().lower()
    if not normalized:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email is required")
    return normalized


async def get_auth_user_email(db: AsyncSession, user_id: uuid.UUID) -> str | None:
    result = await db.execute(
        text("SELECT email FROM auth.users WHERE id = :user_id"),
        {"user_id": str(user_id)},
    )
    return result.scalar_one_or_none()


async def get_auth_user_id_by_email(db: AsyncSession, email: str) -> uuid.UUID | None:
    result = await db.execute(
        text("SELECT id FROM auth.users WHERE lower(email) = :email LIMIT 1"),
        {"email": normalize_project_member_email(email)},
    )
    value = result.scalar_one_or_none()
    if value is None:
        return None
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


async def get_effective_user_email(db: AsyncSession, user: "AuthUser") -> str:
    email = normalize_project_member_email(user.email) if user.email else None
    if email:
        return email

    resolved = await get_auth_user_email(db, user.id)
    if not resolved:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Projects require an email-based account",
        )
    return normalize_project_member_email(resolved)


async def claim_project_access_for_user(db: AsyncSession, user: "AuthUser") -> None:
    if not user.email:
        return

    normalized_email = normalize_project_member_email(user.email)
    await db.execute(
        text(
            """
            DELETE FROM project_access pending
            USING project_access existing
            WHERE lower(pending.email) = :email
              AND pending.user_id IS NULL
              AND existing.project_id = pending.project_id
              AND existing.user_id = :user_id
            """
        ),
        {"user_id": str(user.id), "email": normalized_email},
    )
    await db.execute(
        text(
            """
            UPDATE project_access
            SET user_id = :user_id
            WHERE lower(email) = :email
              AND user_id IS NULL
            """
        ),
        {"user_id": str(user.id), "email": normalized_email},
    )


async def count_project_members(db: AsyncSession, project_id: uuid.UUID) -> int:
    return int(
        await db.scalar(
            select(func.count()).select_from(ProjectAccess).where(ProjectAccess.project_id == project_id)
        )
        or 0
    )
