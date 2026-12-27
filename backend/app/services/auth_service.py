"""Database operations for signup, bootstrap, and login."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.auth import UserModel
from app.schemas.auth import PositionEnum, RoleEnum


POSITION_ROLES: dict[str, RoleEnum] = {
    "Customer Support Agent": RoleEnum.END_USER,
    "Sales Representative": RoleEnum.END_USER,
    "Marketing Specialist": RoleEnum.END_USER,
    "HR Specialist": RoleEnum.END_USER,
    "Finance / Accounting Specialist": RoleEnum.END_USER,
    "Operations Coordinator": RoleEnum.END_USER,
    "Product / Project Manager": RoleEnum.END_USER,
    "Other team member": RoleEnum.END_USER,
    "CISO / Head of Security": RoleEnum.SECURITY_AUDITOR,
    "Information Security Analyst": RoleEnum.SECURITY_AUDITOR,
    "Penetration Tester": RoleEnum.SECURITY_AUDITOR,
    "Compliance Officer": RoleEnum.SECURITY_AUDITOR,
    "Risk Manager": RoleEnum.SECURITY_AUDITOR,
    "Internal Auditor": RoleEnum.SECURITY_AUDITOR,
    "Legal Counsel / Data Protection Officer": RoleEnum.SECURITY_AUDITOR,
    "QA Engineer": RoleEnum.SECURITY_AUDITOR,
    "CEO / Founder / General Manager": RoleEnum.CLIENT_ADMIN,
    "CTO / VP Engineering": RoleEnum.CLIENT_ADMIN,
    "IT Manager / Administrator": RoleEnum.CLIENT_ADMIN,
    "Engineering Manager": RoleEnum.CLIENT_ADMIN,
    "DevOps / Platform Engineer": RoleEnum.CLIENT_ADMIN,
    "AI / ML Engineer": RoleEnum.CLIENT_ADMIN,
}


def role_for_position(position: str | PositionEnum) -> RoleEnum | None:
    normalized = position.value if isinstance(position, PositionEnum) else position.strip()
    return POSITION_ROLES.get(normalized)


async def email_exists(db: AsyncSession, email: str) -> bool:
    result = await db.execute(select(UserModel.id).where(UserModel.email == email.lower()))
    return result.scalar_one_or_none() is not None


async def users_exist(db: AsyncSession) -> bool:
    count = await db.scalar(select(func.count()).select_from(UserModel))
    return bool(count)


async def create_user(
    db: AsyncSession,
    *,
    name: str,
    email: str,
    password: str,
    position: str,
    role: RoleEnum,
    status: str,
) -> UserModel:
    user = UserModel(
        name=name.strip(),
        email=email.strip().lower(),
        password_hash=hash_password(password),
        position=position.strip(),
        role=role.value,
        status=status,
        is_active=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user
