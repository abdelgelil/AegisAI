"""Project API contracts."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    name: str = Field(
        min_length=1,
        max_length=160,
        examples=["Support Knowledge Base"],
        description="A name for this project.",
    )
    description: str | None = Field(default=None, max_length=4000)
    endpoint_url: str | None = Field(default=None, alias="endpointUrl", max_length=2048)


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid", populate_by_name=True)

    id: UUID
    name: str
    description: str | None = None
    endpoint_url: str | None = Field(default=None, serialization_alias="endpointUrl")
    status: str
    created_at: datetime = Field(serialization_alias="createdAt")
