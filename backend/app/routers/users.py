from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import AuthUser, get_current_user, is_admin
from app.database import get_db
from app.services.project_access import claim_project_access_for_user

router = APIRouter(prefix="/api", tags=["users"])


class MeResponse(BaseModel):
    id: str
    email: str | None
    is_admin: bool


@router.get("/me", response_model=MeResponse)
async def get_me(
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await claim_project_access_for_user(db, user)
    await db.commit()
    return MeResponse(
        id=str(user.id),
        email=user.email,
        is_admin=is_admin(user),
    )
