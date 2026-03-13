from pydantic import BaseModel
from fastapi import APIRouter, Depends

from app.auth import AuthUser, get_current_user

router = APIRouter(prefix="/api/auth", tags=["auth"])


class UserResponse(BaseModel):
    id: str
    email: str | None = None


@router.get("/me", response_model=UserResponse)
async def get_me(user: AuthUser = Depends(get_current_user)):
    return UserResponse(id=str(user.id), email=user.email)
