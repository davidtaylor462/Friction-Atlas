from datetime import date, datetime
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


class TopPattern(BaseModel):
    id: UUID
    project_id: UUID
    title: str
    status: str
    priority: float
    evidence_strength: str


class Dashboard(BaseModel):
    project_count: int
    experience_count: int
    pattern_count: int
    recurring_count: int
    top_pattern: TopPattern | None
    investigations_active: int
    investigations_to_review: int
    recent_activity: list[Activity]


class Source(BaseModel):
    id: UUID
    project_id: UUID
    kind: str
    source_type: str
    source_name: str
    processing_status: str
    error: str | None
    stale: bool
    processed: int
    total: int
    record_count: int
    skipped_count: int
    ignored_columns: list[str]
    warnings: list[str]
    redactions: dict[str, int]
    created_at: datetime


class Record(BaseModel):
    id: UUID
    text: str
    location: str
    service: str | None = None
    reference: str | None = None
    occurred_on: date | None = None
    has_submitter: bool = False


class Records(BaseModel):
    total: int
    items: list[Record]


class ExperienceCreate(BaseModel):
    text: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000, pattern=_NO_NUL),
    ]
    service: Text = ""
    submitter_ref: Text = ""
    occurred_on: date | None = None
    attested: Literal[True]


class AnalysisRun(BaseModel):
    id: UUID
    status: str
    stage: str
    processed: int
    total: int
    error: str | None
    stale: bool
    warnings: list[str]
    skipped_count: int
    pattern_count: int
    input_tokens: int
    output_tokens: int
    created_at: datetime
    updated_at: datetime


class AnalysisState(BaseModel):
    configured: bool
    record_count: int
    analyzed_count: int
    run: AnalysisRun | None


class Pattern(BaseModel):
    id: UUID
    project_id: UUID
    title: str
    description: str
    category: str
    status: str
    frequency: int
    independent_submitters: int
    unknown_independence: int
    severity: float
    scores: dict[str, float | None]
    priority: float
    high_priority: bool
    evidence_strength: str
    confidence: str
    confidence_reasons: list[str]
    services: list[str]
    journey_stages: list[str]
    created_at: datetime


class SupportingExperience(BaseModel):
    id: UUID
    text: str
    summary: str
    location: str
    source_id: UUID
    source_name: str
    service: str | None
    occurred_on: date | None
    has_submitter: bool
    kind: str
    similarity: float


class InvestigationSummary(BaseModel):
    id: UUID
    project_id: UUID
    pattern_id: UUID | None
    pattern_title: str
    status: str
    stage: str
    outcome: str | None
    error: str | None
    stale: bool
    created_at: datetime


class Citation(BaseModel):
    item_key: str
    stance: str
    quote: str
    valid: bool
    problem: str
    text: str | None
    location: str | None
    source_id: UUID | None
    source_name: str | None
    source_kind: str | None


class Investigation(InvestigationSummary):
    pattern_description: str
    # Written only by app.investigation.check.assess.
    report: dict | None
    warnings: list[str]
    input_tokens: int
    output_tokens: int
    citations: list[Citation]


class PatternDetail(Pattern):
    experiences: list[SupportingExperience]
    investigations: list[InvestigationSummary]
