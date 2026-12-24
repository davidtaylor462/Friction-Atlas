from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, StringConstraints, field_validator

# PostgreSQL text cannot hold NUL, so reject it here instead of failing in the database.
_NO_NUL = r"^[^\x00]*$"
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200, pattern=_NO_NUL)
]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000, pattern=_NO_NUL)]


class Organization(BaseModel):
    id: UUID
    name: str
    industry: str


class Me(BaseModel):
    id: UUID
    email: str
    name: str
    role: str | None
    organization: Organization | None


class OrganizationCreate(BaseModel):
    name: Name
    organization_name: Name
    industry: Name


class ProjectCreate(BaseModel):
    name: Name
    description: Text = ""
    industry: Text = ""


class ProjectUpdate(BaseModel):
    name: Name | None = None
    description: Text | None = None
    industry: Text | None = None
    status: Literal["active", "archived"] | None = None

    @field_validator("*", mode="before")
    @classmethod
    def omit_instead_of_null(cls, value):
        if value is None:
            raise ValueError("omit the field instead of sending null")
        return value


class Project(BaseModel):
    id: UUID
    name: str
    description: str
    industry: str
    status: str
    created_at: datetime


class Activity(BaseModel):
    action: str
    resource_type: str
    resource_id: UUID
    created_at: datetime


class Dashboard(BaseModel):
    project_count: int
    recent_activity: list[Activity]
