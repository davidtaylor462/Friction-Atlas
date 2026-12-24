"""Organization settings, members, invitations and each project's scoring."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from app.agents.client import is_configured
from app.analysis import scoring
from app.analysis.pipeline import MIN_INDEPENDENT
from app.core.auth import emails_are_confirmed
from app.core.config import settings
from app.db.session import TenantDb, TenantSession, UserDb, UserSession, require_role
from app.schemas import (
    InvitationCreate,
    JoinOrganization,
    MemberUpdate,
    ProjectSettings,
    Settings,
    SettingsUpdate,
)

router = APIRouter()
Admin = require_role("admin")
Writer = require_role("admin", "analyst")


def _expired(db: TenantDb, days: int) -> int:
    return db.conn.execute(
        "select count(*) as n from atlas.data_sources"
        " where created_at < now() - make_interval(days => %s)",
        (days,),
    ).fetchone()["n"]


def _read(db: TenantDb) -> dict:
    organization = db.conn.execute(
        "select name, industry, retention_days from atlas.organizations where id = %s",
        (db.org_id,),
    ).fetchone()
    members = db.conn.execute(
        "select id, name, email, role from atlas.users where organization_id = %s"
        " order by created_at",
        (db.org_id,),
    ).fetchall()
    # Row-level security shows invitations to admins only.
    invitations = db.conn.execute(
        "select id, email, role, code, expires_at from atlas.invitations order by created_at"
    ).fetchall()
    return {
        "organization": organization,
        "members": members,
        "invitations": invitations,
        "ai": {"configured": is_configured(), "model": settings.analysis_model},
    }


@router.get("/settings", response_model=Settings)
def read_settings(db: TenantDb = TenantSession):
    return _read(db)


@router.get("/settings/retention")
def preview_retention(days: int = Query(ge=1, le=36500), db: TenantDb = Admin):
    return {"sources": _expired(db, days)}


@router.patch("/settings", response_model=Settings)
def update_settings(body: SettingsUpdate, db: TenantDb = Admin):
    changes = body.model_dump(exclude_unset=True, exclude={"confirm_deletion"})
    days = changes.get("retention_days")
    if days:
        doomed = _expired(db, days)
        if doomed and body.confirm_deletion != doomed:
            raise HTTPException(409, "retention_would_delete")
    for column, value in changes.items():
        if column != "retention_days" and value is None:
            continue
        # The column name is one of the three fields of SettingsUpdate.
        db.conn.execute(
            f"update atlas.organizations set {column} = %s where id = %s", (value, db.org_id)
        )
    if changes:
        db.audit("settings.updated", "organization", db.org_id)
    return _read(db)


@router.post("/invitations", response_model=Settings, status_code=201)
def invite(body: InvitationCreate, db: TenantDb = Admin):
    email = body.email.lower()
    if db.conn.execute(
        "select 1 from atlas.users where organization_id = %s and lower(email) = %s",
        (db.org_id, email),
    ).fetchone():
        raise HTTPException(409, "already_member")
    db.conn.execute(
        "delete from atlas.invitations where email = %s and expires_at <= now()", (email,)
    )
    try:
        row = db.conn.execute(
            "insert into atlas.invitations (organization_id, email, role, invited_by)"
            " values (%s, %s, %s, %s) returning id",
            (db.org_id, email, body.role, db.identity.user_id),
        ).fetchone()
    except UniqueViolation as exc:
        raise HTTPException(409, "already_invited") from exc
    db.audit("member.invited", "invitation", row["id"])
    return _read(db)


@router.delete("/invitations/{invitation_id}", response_model=Settings)
def withdraw_invitation(invitation_id: UUID, db: TenantDb = Admin):
    gone = db.conn.execute(
        "delete from atlas.invitations where id = %s returning id", (invitation_id,)
    ).fetchone()
    if gone is None:
        raise HTTPException(404, "invitation_not_found")
    db.audit("invitation.withdrawn", "invitation", invitation_id)
    return _read(db)


@router.post("/invitations/{invitation_id}/accept")
def accept_invitation(invitation_id: UUID, body: JoinOrganization, db: UserDb = UserSession):
    # An invitation is matched on the email address, so the address has to have been proved.
    if not settings.local and not emails_are_confirmed():
        raise HTTPException(503, "invitations_unavailable")
    try:
        row = db.conn.execute(
            "select atlas.accept_invitation(%s, %s, %s, %s) as id",
            (invitation_id, db.identity.email, body.name, body.code),
        ).fetchone()
    except UniqueViolation as exc:
        raise HTTPException(409, "already_registered") from exc
    if row["id"] is None:
        raise HTTPException(404, "invitation_not_found")
    return {"id": row["id"]}


def _other_admin(db: TenantDb, member_id: UUID) -> str:
    """The member's role. Locks the admins, so two requests cannot remove each other."""
    admins = db.conn.execute(
        "select id from atlas.users where organization_id = %s and role = 'admin' for update",
        (db.org_id,),
    ).fetchall()
    member = db.conn.execute(
        "select role from atlas.users where id = %s and organization_id = %s",
        (member_id, db.org_id),
    ).fetchone()
    if member is None:
        raise HTTPException(404, "member_not_found")
    if [a["id"] for a in admins] == [member_id]:
        raise HTTPException(409, "last_admin")
    return member["role"]


def _withdraw_sent_by(db: TenantDb, member_id: UUID) -> None:
    """Otherwise someone who loses the admin role could come back through their own invitation."""
    db.conn.execute("delete from atlas.invitations where invited_by = %s", (member_id,))


@router.patch("/members/{member_id}", response_model=Settings)
def change_role(member_id: UUID, body: MemberUpdate, db: TenantDb = Admin):
    if body.role != "admin":
        _other_admin(db, member_id)
        _withdraw_sent_by(db, member_id)  # while the caller may still be an admin
    changed = db.conn.execute(
        "update atlas.users set role = %s where id = %s and organization_id = %s returning id",
        (body.role, member_id, db.org_id),
    ).fetchone()
    if changed is None:
        raise HTTPException(404, "member_not_found")
    db.audit("member.role_changed", "user", member_id)
    if member_id == db.identity.user_id:
        db.role = body.role
        db.set_context()
    return _read(db)


@router.delete("/members/{member_id}")
def remove_member(member_id: UUID, db: TenantDb = Admin):
    _other_admin(db, member_id)
    db.audit("member.removed", "user", member_id)  # while the caller may still write it
    _withdraw_sent_by(db, member_id)
    db.conn.execute(
        "delete from atlas.users where id = %s and organization_id = %s", (member_id, db.org_id)
    )
    return {}


def _project_settings(db: TenantDb, project_id: UUID) -> dict:
    row = db.conn.execute(
        "select project_settings from atlas.projects where id = %s", (project_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "project_not_found")
    return row["project_settings"]


def _scoring(stored: dict) -> dict:
    return {
        "weights": {**scoring.DEFAULT_WEIGHTS, **stored.get("weights", {})},
        "min_independent": stored.get("min_independent", MIN_INDEPENDENT),
    }


@router.get("/projects/{project_id}/settings", response_model=ProjectSettings)
def read_project_settings(project_id: UUID, db: TenantDb = TenantSession):
    return _scoring(_project_settings(db, project_id))


@router.put("/projects/{project_id}/settings", response_model=ProjectSettings)
def update_project_settings(project_id: UUID, body: ProjectSettings, db: TenantDb = Writer):
    stored = {**_project_settings(db, project_id), **body.model_dump()}
    db.conn.execute(
        "update atlas.projects set project_settings = %s where id = %s",
        (Jsonb(stored), project_id),
    )
    # Priority is arithmetic on saved scores, so it can change now. Who counts as recurring
    # depends on the grouping, so that waits for the next analysis.
    patterns = db.conn.execute(
        "select id, scores, evidence_strength from atlas.friction_patterns where project_id = %s",
        (project_id,),
    ).fetchall()
    for p in patterns:
        total = scoring.priority(p["scores"], _scoring(stored)["weights"])
        db.conn.execute(
            "update atlas.friction_patterns set priority = %s, high_priority = %s where id = %s",
            (total, total >= scoring.HIGH_PRIORITY and p["evidence_strength"] != "low", p["id"]),
        )
    db.audit("project.settings_changed", "project", project_id)
    return _scoring(stored)
