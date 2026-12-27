"""Pydantic contracts for cookie-based authentication."""

from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RoleEnum(str, Enum):
    END_USER = "END_USER"
    CLIENT_ADMIN = "CLIENT_ADMIN"
    SECURITY_AUDITOR = "SECURITY_AUDITOR"


class PositionEnum(str, Enum):
    """Accepted signup positions; the backend derives roles from these values."""

    CUSTOMER_SUPPORT_AGENT = "Customer Support Agent"
    SALES_REPRESENTATIVE = "Sales Representative"
    MARKETING_SPECIALIST = "Marketing Specialist"
    HR_SPECIALIST = "HR Specialist"
    FINANCE_ACCOUNTING_SPECIALIST = "Finance / Accounting Specialist"
    OPERATIONS_COORDINATOR = "Operations Coordinator"
    PRODUCT_PROJECT_MANAGER = "Product / Project Manager"
    OTHER_TEAM_MEMBER = "Other team member"
    CISO_HEAD_OF_SECURITY = "CISO / Head of Security"
    INFORMATION_SECURITY_ANALYST = "Information Security Analyst"
    PENETRATION_TESTER = "Penetration Tester"
    COMPLIANCE_OFFICER = "Compliance Officer"
    RISK_MANAGER = "Risk Manager"
    INTERNAL_AUDITOR = "Internal Auditor"
    LEGAL_COUNSEL_DATA_PROTECTION_OFFICER = "Legal Counsel / Data Protection Officer"
    QA_ENGINEER = "QA Engineer"
    CEO_FOUNDER_GENERAL_MANAGER = "CEO / Founder / General Manager"
    CTO_VP_ENGINEERING = "CTO / VP Engineering"
    IT_MANAGER_ADMINISTRATOR = "IT Manager / Administrator"
    ENGINEERING_MANAGER = "Engineering Manager"
    DEVOPS_PLATFORM_ENGINEER = "DevOps / Platform Engineer"
    AI_ML_ENGINEER = "AI / ML Engineer"


class _AuthModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class UserSignupRequest(_AuthModel):
    full_name: str = Field(alias="fullName", min_length=2, max_length=160)
    email: EmailStr
    password: str = Field(min_length=8, max_length=256, repr=False)
    position: PositionEnum
    # Accepted for compatibility with the frontend; the server always derives the role.
    role: str | None = Field(default=None, exclude=True)


class UserLoginRequest(_AuthModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256, repr=False)


class BootstrapAdminRequest(_AuthModel):
    full_name: str = Field(alias="fullName", min_length=2, max_length=160)
    email: EmailStr
    password: str = Field(min_length=12, max_length=256, repr=False)
    position: PositionEnum = PositionEnum.IT_MANAGER_ADMINISTRATOR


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
    user: UserResponse | None


class PendingUsersResponse(_AuthModel):
    users: list[UserResponse]
