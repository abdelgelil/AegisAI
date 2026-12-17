"""Pydantic contracts for cookie-based authentication."""

from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RoleEnum(str, Enum):
    END_USER = "END_USER"
    CLIENT_ADMIN = "CLIENT_ADMIN"
    SECURITY_AUDITOR = "SECURITY_AUDITOR"


class _AuthModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class UserSignupRequest(_AuthModel):
    full_name: str = Field(alias="fullName", min_length=2, max_length=160)
    email: EmailStr
    password: str = Field(min_length=8, max_length=256, repr=False)
    position: str = Field(min_length=2, max_length=120)
    # Accepted for compatibility with the frontend; the server always derives the role.
    role: str | None = Field(default=None, exclude=True)


class UserLoginRequest(_AuthModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256, repr=False)


class BootstrapAdminRequest(_AuthModel):
    full_name: str = Field(alias="fullName", min_length=2, max_length=160)
    email: EmailStr
    password: str = Field(min_length=12, max_length=256, repr=False)
    position: str = Field(default="IT Manager / Administrator", max_length=120)


class UserCreateRequest(UserSignupRequest):
    role: RoleEnum = RoleEnum.END_USER


class UserResponse(_AuthModel):
    id: UUID
    email: EmailStr
    full_name: str = Field(serialization_alias="fullName")
    position: str
    role: RoleEnum
    status: str


class UserEnvelope(_AuthModel):
    user: UserResponse


class PendingUsersResponse(_AuthModel):
    users: list[UserResponse]
