import asyncio
import hashlib
import uuid
from dataclasses import dataclass

import httpx
import sentry_sdk
from cachetools import TTLCache
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings

security = HTTPBearer()

_TOKEN_CACHE: TTLCache = TTLCache(maxsize=1024, ttl=60)
_TOKEN_CACHE_LOCK = asyncio.Lock()


@dataclass
class AuthUser:
    id: uuid.UUID
    email: str | None = None


def is_admin(user: AuthUser) -> bool:
    if not user.email or not settings.ADMIN_EMAILS:
        return False
    admin_list = [e.strip().lower() for e in settings.ADMIN_EMAILS.split(",") if e.strip()]
    return user.email.lower() in admin_list


async def get_project_for_user_or_admin(
    db: AsyncSession, project_id: str, user: AuthUser,
):
    from app.models.project import Project
    from app.models.project_access import ProjectAccess

    query = select(Project).where(Project.id == uuid.UUID(project_id))
    if not is_admin(user):
        query = query.where(
            exists(
                select(1).where(
                    ProjectAccess.project_id == Project.id,
                    ProjectAccess.user_id == user.id,
                )
            )
        )
    result = await db.execute(query)
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return project


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> AuthUser:
    token = credentials.credentials

    # Dev bypass: skip Supabase validation when DEV_AUTH_TOKEN matches
    if settings.DEV_AUTH_TOKEN and token == settings.DEV_AUTH_TOKEN:
        user = AuthUser(
            id=uuid.UUID(settings.DEV_AUTH_USER_ID) if settings.DEV_AUTH_USER_ID else uuid.uuid4(),
            email=settings.DEV_AUTH_EMAIL or "dev@localhost",
        )
        sentry_sdk.set_user({"id": str(user.id), "email": user.email})
        return user

    cache_key = hashlib.sha256(token.encode()).hexdigest()
    async with _TOKEN_CACHE_LOCK:
        cached = _TOKEN_CACHE.get(cache_key)
    if cached is not None:
        sentry_sdk.set_user({"id": str(cached.id), "email": cached.email})
        return cached

    if not settings.SUPABASE_URL or not settings.SUPABASE_PUBLISHABLE_KEY:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Supabase auth is not configured",
        )
    if not settings.SUPABASE_PUBLISHABLE_KEY.startswith("sb_publishable_"):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Invalid Supabase publishable key configuration",
        )

    try:
        async with httpx.AsyncClient(timeout=settings.SUPABASE_AUTH_TIMEOUT_SECONDS) as client:
            response = await client.get(
                f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/user",
                headers={
                    "Authorization": f"Bearer {token}",
                    "apikey": settings.SUPABASE_PUBLISHABLE_KEY,
                },
            )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not validate Supabase session",
        ) from exc

    if response.status_code != status.HTTP_200_OK:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")

    payload = response.json()
    user_id = payload.get("id")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")

    user = AuthUser(id=uuid.UUID(user_id), email=payload.get("email"))
    async with _TOKEN_CACHE_LOCK:
        _TOKEN_CACHE[cache_key] = user
    sentry_sdk.set_user({"id": str(user.id), "email": user.email})
    return user


async def require_admin(user: AuthUser = Depends(get_current_user)) -> AuthUser:
    if not is_admin(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return user
