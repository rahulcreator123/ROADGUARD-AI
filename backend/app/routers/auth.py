from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select

from ..config import settings
from ..deps import CurrentUser, DbSession
from ..models import User, UserSettings
from ..schemas import LoginIn, MeOut, RegisterIn, SettingsOut, TokenOut, UserOut
from ..security import create_access_token, hash_password, verify_password
from ..services.audit import log_audit
from ..utils import utcnow

router = APIRouter(prefix="/auth", tags=["auth"])


def _settings_for(db: DbSession, user: User) -> UserSettings:
    if user.settings is None:
        row = UserSettings(user_id=user.id)
        db.add(row)
        db.flush()
        user.settings = row
    return user.settings


def _token_for(user: User) -> TokenOut:
    token = create_access_token(subject=str(user.id), role=user.role, email=user.email)
    return TokenOut(
        access_token=token,
        expires_in_minutes=settings.token_ttl_minutes,
        user=UserOut.model_validate(user),
    )


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterIn, db: DbSession) -> TokenOut:
    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists")
    user = User(
        email=payload.email,
        name=payload.name,
        password_hash=hash_password(payload.password),
        role="user",
        is_active=True,
    )
    db.add(user)
    db.flush()
    db.add(
        UserSettings(
            user_id=user.id,
            share_reports_anonymously=True,
            sensor_monitoring_consent=False,
            location_permission_ack=False,
            notify_emergency_contacts=True,
            data_retention_days=365,
            demo_mode=True,
        )
    )
    db.flush()
    log_audit(db, action="auth.register", user=user, entity_type="user", entity_id=str(user.id), detail="New account registered")
    db.commit()
    db.refresh(user)
    return _token_for(user)


@router.post("/login", response_model=TokenOut)
def login(payload: LoginIn, db: DbSession) -> TokenOut:
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This account has been deactivated")
    user.last_login_at = utcnow()
    log_audit(db, action="auth.login", user=user, entity_type="user", entity_id=str(user.id))
    db.commit()
    db.refresh(user)
    return _token_for(user)


@router.get("/me", response_model=MeOut)
def me(db: DbSession, user: CurrentUser) -> MeOut:
    user_settings = _settings_for(db, user)
    db.commit()
    return MeOut(user=UserOut.model_validate(user), settings=SettingsOut.model_validate(user_settings))
