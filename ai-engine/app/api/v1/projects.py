"""Project routes restricted to the authenticated owner's records."""

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.auth import UserModel
from app.models.project import ProjectModel
from app.schemas.project import ProjectCreate, ProjectResponse
from app.services.project_service import get_owned_project


router = APIRouter()


@router.get("/", response_model=list[ProjectResponse])
async def list_projects(
    db: AsyncSession = Depends(get_db),
    current_user: UserModel = Depends(get_current_user),
) -> list[ProjectResponse]:
    result = await db.execute(
        select(ProjectModel)
        .where(ProjectModel.owner_id == current_user.id)
        .order_by(ProjectModel.created_at.desc())
    )
    return [ProjectResponse.model_validate(project) for project in result.scalars().all()]


@router.post("/", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_project(
    project: ProjectCreate,
    db: AsyncSession = Depends(get_db),
    current_user: UserModel = Depends(get_current_user),
) -> ProjectResponse:
    db_project = ProjectModel(
        owner_id=current_user.id,
        name=project.name.strip(),
        description=project.description,
        endpoint_url=project.endpoint_url,
        status="active",
    )
    db.add(db_project)
    await db.commit()
    await db.refresh(db_project)
    return ProjectResponse.model_validate(db_project)


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: UserModel = Depends(get_current_user),
) -> ProjectResponse:
    project = await get_owned_project(db, project_id, current_user.id)
    return ProjectResponse.model_validate(project)
