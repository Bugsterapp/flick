from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.auth import AuthUser, get_current_user, is_admin

router = APIRouter(prefix="/api", tags=["users"])


class MeResponse(BaseModel):
    id: str
    email: str | None
    is_admin: bool


@router.get("/me", response_model=MeResponse)
async def get_me(user: AuthUser = Depends(get_current_user)):
    return MeResponse(
        id=str(user.id),
        email=user.email,
        is_admin=is_admin(user),
    )
