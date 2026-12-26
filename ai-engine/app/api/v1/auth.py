"""Cookie-based authentication and administrator account approval."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.security import (
    create_access_token,
    ensure_auth_configured,
    get_current_user,
    hash_password,
    require_roles,
    verify_password,
)
from app.core.rate_limit import enforce_email_limit
from app.models.auth import UserModel
from app.schemas.auth import (
    BootstrapAdminRequest,
    PendingUsersResponse,
    RoleEnum,
    UserEnvelope,
    UserLoginRequest,
    UserResponse,
    UserSignupRequest,
)
from app.services.auth_service import create_user, email_exists, role_for_position, users_exist


router = APIRouter()
_BOOTSTRAP_LOCK_ID = 5_729_184_310
_DUMMY_PASSWORD_HASH = hash_password("nonexistent-account-password")


def _user_response(user: UserModel) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.name,
        position=user.position,
        role=RoleEnum(user.role),
        status=user.status,
    )


def _set_session_cookie(response: Response, user: UserModel) -> None:
    token, ttl_seconds = create_access_token(user.id)
    response.set_cookie(
        key="aegis_access_token",
        value=token,
        max_age=ttl_seconds,
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite="lax",
        path="/",
    )


@router.post(
    "/bootstrap",
    response_model=UserEnvelope,
    status_code=status.HTTP_201_CREATED,
    summary="Create the initial administrator (one time)",
    responses={409: {"description": "The initial administrator has already been configured."}},
)
async def bootstrap_first_admin(
    payload: BootstrapAdminRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> UserEnvelope:
    """Create the first administrator once, serialized with a PostgreSQL advisory lock."""
    await enforce_email_limit(request, "bootstrap", str(payload.email), 5)
    if settings.AUTH_REQUIRED:
        ensure_auth_configured()
    await db.execute(text("SELECT pg_advisory_xact_lock(:lock_id)"), {"lock_id": _BOOTSTRAP_LOCK_ID})
    if await users_exist(db):
        await db.rollback()
        raise HTTPException(status_code=409, detail="Initial administrator is already configured.")
    try:
        user = await create_user(
            db,
            name=payload.full_name,
            email=str(payload.email),
            password=payload.password,
            position=payload.position.value,
            role=RoleEnum.CLIENT_ADMIN,
            status="active",
        )
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Initial administrator could not be created.") from None
    if settings.AUTH_REQUIRED:
        _set_session_cookie(response, user)
    return UserEnvelope(user=_user_response(user))


@router.post(
    "/signup",
    response_model=UserEnvelope,
    status_code=status.HTTP_201_CREATED,
    summary="Create an account",
    responses={409: {"description": "This email already has an account; choose a different email."}},
)
async def signup(
    payload: UserSignupRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> UserEnvelope:
    """Register from an approved job title; elevated roles await admin approval."""
    await enforce_email_limit(request, "signup", str(payload.email), 5)
    if settings.AUTH_REQUIRED:
        ensure_auth_configured()
    role = role_for_position(payload.position)
    if role is None:
        raise HTTPException(status_code=422, detail="Select a valid position.")
    email = str(payload.email).strip().lower()
    await db.execute(text("SELECT pg_advisory_xact_lock(:lock_id)"), {"lock_id": _BOOTSTRAP_LOCK_ID})
    if not await users_exist(db):
        await db.rollback()
        raise HTTPException(status_code=409, detail="Initialize the first administrator before signup.")
    if await email_exists(db, email):
        await db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user_status = "active" if role == RoleEnum.END_USER else "pending"
    try:
        user = await create_user(
            db,
            name=payload.full_name,
            email=email,
            password=payload.password,
            position=payload.position.value,
            role=role,
            status=user_status,
        )
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists.") from None
    if settings.AUTH_REQUIRED and user.is_active and user.status == "active":
        _set_session_cookie(response, user)
    return UserEnvelope(user=_user_response(user))


@router.post(
    "/login",
    response_model=UserEnvelope,
    summary="Check account credentials",
    description="API access is public unless AUTH_REQUIRED=true. Login is only needed when signed sessions are enabled.",
    responses={401: {"description": "The email or password was not accepted."}},
)
async def login(
    credentials: UserLoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> UserEnvelope:
    await enforce_email_limit(request, "login", str(credentials.email), 10)
    if settings.AUTH_REQUIRED:
        ensure_auth_configured()
    email = str(credentials.email).strip().lower()
    result = await db.execute(select(UserModel).where(UserModel.email == email))
    user = result.scalar_one_or_none()
    password_hash = user.password_hash if user else _DUMMY_PASSWORD_HASH
    password_valid = verify_password(credentials.password, password_hash)
    if user is None or not password_valid or not user.is_active:
        raise HTTPException(status_code=401, detail="Incorrect email or password.")
    if user.status != "active":
        raise HTTPException(status_code=403, detail="Your account is waiting for administrator approval.")
    if settings.AUTH_REQUIRED:
        _set_session_cookie(response, user)
    return UserEnvelope(user=_user_response(user))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response) -> Response:
    response.delete_cookie(
        key="aegis_access_token",
        path="/",
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite="lax",
    )
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=UserEnvelope)
async def get_current_user_profile(
    current_user: UserModel = Depends(get_current_user),
) -> UserEnvelope:
    if not settings.AUTH_REQUIRED:
        return UserEnvelope(user=None)
    return UserEnvelope(user=_user_response(current_user))


@router.get("/users/pending", response_model=PendingUsersResponse)
async def list_pending_users(
    db: AsyncSession = Depends(get_db),
    _admin: UserModel = Depends(require_roles(RoleEnum.CLIENT_ADMIN.value)),
) -> PendingUsersResponse:
    result = await db.execute(
        select(UserModel).where(UserModel.status == "pending").order_by(UserModel.created_at)
    )
    return PendingUsersResponse(users=[_user_response(user) for user in result.scalars().all()])


@router.post("/users/{user_id}/approve", response_model=UserEnvelope)
async def approve_user(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
    _admin: UserModel = Depends(require_roles(RoleEnum.CLIENT_ADMIN.value)),
) -> UserEnvelope:
    user = await db.get(UserModel, user_id)
    if user is None or user.status != "pending":
        raise HTTPException(status_code=404, detail="Pending user not found.")
    user.status = "active"
    user.is_active = True
    await db.commit()
    await db.refresh(user)
    return UserEnvelope(user=_user_response(user))
