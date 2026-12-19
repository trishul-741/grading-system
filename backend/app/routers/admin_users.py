"""Administrator-only account lifecycle. No credential material is returned."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.authorization import authenticated_actor
from app.auth.dependencies import get_current_user
from app.auth.security import hash_password
from app.auth.service import revoke_user_sessions
from app.database import get_db
from app.enums import UserRole
from app.models.user import User
from app.schemas.auth import LoginRequest, RegisterRequest, UserResponse


def administrator(response: Response, db: Session = Depends(get_db),
                  actor: User = Depends(get_current_user)) -> User:
    actor = authenticated_actor(db, actor)
    if actor.role != UserRole.ADMIN:
        raise HTTPException(403, "Administrator permission is required")
    response.headers['Cache-Control'] = 'no-store'
    return actor


router = APIRouter(prefix='/admin/users', tags=['User administration'],
                   dependencies=[Depends(administrator)])


class CreateUser(RegisterRequest):
    role: UserRole


class PasswordReset(BaseModel):
    model_config = ConfigDict(extra='forbid')
    password: SecretStr = Field(min_length=12, max_length=1024)
    _encoding = field_validator('password')(LoginRequest.validate_password_encoding.__func__)


class AccountStatus(BaseModel):
    model_config = ConfigDict(extra='forbid')
    is_active: bool = Field(strict=True)


class UserPage(BaseModel):
    items: list[UserResponse]
    total: int


@router.get('', response_model=UserPage)
def list_users(q: str = Query('', max_length=255), role: UserRole | None = None,
               offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100),
               db: Session = Depends(get_db)):
    filters = []
    if q.strip():
        filters.append(or_(func.lower(User.name).contains(q.strip().lower(), autoescape=True),
                           func.lower(User.email).contains(q.strip().lower(), autoescape=True)))
    if role:
        filters.append(User.role == role)
    total = db.scalar(select(func.count()).select_from(User).where(*filters))
    items = db.scalars(select(User).where(*filters).order_by(User.name, User.id).offset(offset).limit(limit)).all()
    return {'items': items, 'total': total}


@router.post('', response_model=UserResponse, status_code=201)
def create_user(data: CreateUser, db: Session = Depends(get_db)):
    if db.scalar(select(User.id).where(func.lower(User.email) == data.email)):
        raise HTTPException(409, 'An account already exists for this email')
    user = User(name=data.name, email=data.email, role=data.role, is_active=True,
                password_hash=hash_password(data.password.get_secret_value()))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'An account already exists for this email') from None
    db.refresh(user)
    return user


def target_user(db: Session, user_id: UUID) -> User:
    user = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:
        raise HTTPException(404, 'Account not found')
    return user


@router.post('/{user_id}/password', status_code=204)
def reset_password(user_id: UUID, data: PasswordReset, db: Session = Depends(get_db),
                   actor: User = Depends(administrator)):
    if user_id == actor.id:
        raise HTTPException(409, 'Use the administrative CLI to reset your own password')
    user = target_user(db, user_id)
    user.password_hash = hash_password(data.password.get_secret_value())
    revoke_user_sessions(db, user.id)
    db.commit()
    return Response(status_code=204, headers={'Cache-Control': 'no-store'})


@router.patch('/{user_id}/status', response_model=UserResponse)
def update_status(user_id: UUID, data: AccountStatus, db: Session = Depends(get_db),
                  actor: User = Depends(administrator)):
    if user_id == actor.id:
        raise HTTPException(409, 'You cannot change your own account status')
    user = target_user(db, user_id)
    # Administrator deactivation stays with the operator CLI, preventing
    # concurrent UI requests from disabling every administrator.
    if user.role == UserRole.ADMIN and not data.is_active:
        raise HTTPException(409, 'Use the administrative CLI to disable an administrator')
    user.is_active = data.is_active
    if not data.is_active:
        revoke_user_sessions(db, user.id)
    db.commit()
    db.refresh(user)
    return user
