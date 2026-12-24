from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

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


class Offer(BaseModel):
    id: UUID
    organization_name: str
    role: str


class Me(BaseModel):
    id: UUID
    email: str
    name: str
    role: str | None
    organization: Organization | None
    invitations: list[Offer]


class OrganizationCreate(BaseModel):
    name: Name
    organization_name: Name
    industry: Name
    # Set once the person has been shown their invitations and chose not to take one.
    decline_invitations: bool = False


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


class InvestigationSummary(BaseModel):
    id: UUID
    project_id: UUID
    pattern_id: UUID | None
    pattern_title: str
    status: str
    stage: str
    outcome: str | None
    review_status: str | None
    error: str | None
    stale: bool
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
    analyzed_count: int
    approved_findings: int
    pattern_count: int
    recurring_count: int
    top_patterns: list[TopPattern]
    emerging_patterns: list[TopPattern]
    investigations_active: int
    investigations_to_review: int
    recent_investigations: list[InvestigationSummary]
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


class DeletionCounts(BaseModel):
    sources: int
    records: int
    patterns: int
    investigations: int
    reports: int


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


class Review(BaseModel):
    item_key: str | None
    decision: str
    statement: str | None
    note: str
    reviewer: str | None
    created_at: datetime


class ReviewCreate(BaseModel):
    item_key: Name
    decision: Literal["approve", "edit", "reject"]
    statement: (
        Annotated[
            str,
            StringConstraints(
                strip_whitespace=True, min_length=1, max_length=2000, pattern=_NO_NUL
            ),
        ]
        | None
    ) = None
    note: Text = ""

    @model_validator(mode="after")
    def edit_needs_wording(self):
        if self.decision == "edit" and self.statement is None:
            raise ValueError("an edit needs a new statement")
        return self


class Decision(BaseModel):
    decision: Literal["approve", "reject"]
    revision: int
    note: Text = ""


class ReportSummary(BaseModel):
    investigation_id: UUID
    project_id: UUID
    project_name: str
    pattern_title: str
    version: int
    approved_by: str | None
    approved_at: datetime
    stale: bool


class Investigation(InvestigationSummary):
    pattern_description: str
    # Written only by app.investigation.check.assess.
    report: dict | None
    warnings: list[str]
    input_tokens: int
    output_tokens: int
    citations: list[Citation]
    reviews: list[Review]
    revision: int
    report_version: int | None
    evidence_lost: bool


class RelatedPattern(BaseModel):
    id: UUID
    title: str
    status: str
    reasons: list[str]


class MapPattern(BaseModel):
    id: UUID
    title: str
    status: str


class MapCell(BaseModel):
    service: str
    stage: str
    reports: int
    people: int
    severity: float
    patterns: list[MapPattern]


class FrictionMap(BaseModel):
    services: list[str]
    stages: list[str]
    categories: list[str]
    cells: list[MapCell]


class PatternDetail(Pattern):
    related: list[RelatedPattern]
    experiences: list[SupportingExperience]
    investigations: list[InvestigationSummary]


Role = Literal["admin", "analyst", "viewer"]


class OrganizationSettings(BaseModel):
    name: str
    industry: str
    retention_days: int | None


class Member(BaseModel):
    id: UUID
    name: str
    email: str
    role: str


class Invitation(BaseModel):
    id: UUID
    email: str
    role: str
    code: str
    expires_at: datetime


class AiSettings(BaseModel):
    configured: bool
    model: str


class Settings(BaseModel):
    organization: OrganizationSettings
    members: list[Member]
    invitations: list[Invitation]
    ai: AiSettings


class SettingsUpdate(BaseModel):
    name: Name | None = None
    industry: Name | None = None
    retention_days: Annotated[int, Field(ge=1, le=36500)] | None = None
    confirm_deletion: int | None = None


class InvitationCreate(BaseModel):
    email: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, max_length=320, pattern=r"^[^@\s\x00]+@[^@\s\x00]+$"
        ),
    ]
    role: Role


class JoinOrganization(BaseModel):
    name: Name
    code: Name


class MemberUpdate(BaseModel):
    role: Role


Weight = Annotated[float, Field(ge=0, le=1)]
Component = Literal["frequency", "severity", "reach", "persistence", "actionability", "equity"]


class ProjectSettings(BaseModel):
    weights: dict[Component, Weight]
    min_independent: Annotated[int, Field(ge=2, le=100)]

    @field_validator("weights")
    @classmethod
    def something_must_count(cls, weights):
        # Equity is never assessed, so a weight on it alone would rank nothing.
        if not any(v for k, v in weights.items() if k != "equity"):
            raise ValueError("give at least one score a weight above zero")
        return weights


class Opportunity(BaseModel):
    id: UUID
    investigation_id: UUID
    project_id: UUID
    pattern_title: str
    status: str
    stale: bool
    title: str
    action: str
    expected_benefit: str
    responsible: str
    resources: str
    risks: str
    measurement: str
    impact: str
    complexity: str
    cost: str
    time: str
    based_on: list[str]
    people_affected: int
    evidence_strength: str
    score: float


class OpportunityState(BaseModel):
    status: str | None
    error: str | None
    items: list[Opportunity]


class OpportunityDecision(BaseModel):
    status: Literal["proposed", "accepted", "dismissed"]
