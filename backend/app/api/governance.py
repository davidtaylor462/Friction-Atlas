"""Deleting data: admins only, always with a preview of what will go."""

from uuid import UUID

from fastapi import APIRouter, HTTPException

from app import deletion, storage
from app.db.session import TenantDb, require_role
from app.schemas import DeletionCounts

router = APIRouter()
Admin = require_role("admin")


def _source_project(db: TenantDb, source_id: UUID) -> UUID:
    row = db.conn.execute(
        "select project_id from atlas.data_sources where id = %s", (source_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "source_not_found")
    return row["project_id"]


def _project(db: TenantDb, project_id: UUID) -> UUID:
    if not db.conn.execute("select 1 from atlas.projects where id = %s", (project_id,)).fetchone():
        raise HTTPException(404, "project_not_found")
    return project_id


def _delete(db: TenantDb, project_id: UUID, source_ids: list[UUID] | None) -> dict:
    try:
        return deletion.delete(db.conn, project_id, source_ids)
    except deletion.Busy as exc:
        raise HTTPException(409, "deletion_busy") from exc
    except storage.StorageError as exc:
        raise HTTPException(503, "storage_unavailable") from exc


@router.get("/sources/{source_id}/deletion", response_model=DeletionCounts)
def preview_source(source_id: UUID, db: TenantDb = Admin):
    return deletion.counts(deletion.plan(db.conn, _source_project(db, source_id), [source_id]))


@router.delete("/sources/{source_id}", response_model=DeletionCounts)
def delete_source(source_id: UUID, db: TenantDb = Admin):
    result = _delete(db, _source_project(db, source_id), [source_id])
    db.audit("source.deleted", "data_source", source_id)
    return result


@router.get("/projects/{project_id}/deletion", response_model=DeletionCounts)
def preview_project(project_id: UUID, db: TenantDb = Admin):
    return deletion.counts(deletion.plan(db.conn, _project(db, project_id)))


@router.delete("/projects/{project_id}", response_model=DeletionCounts)
def delete_project(project_id: UUID, db: TenantDb = Admin):
    result = _delete(db, _project(db, project_id), None)
    db.audit("project.deleted", "project", project_id)
    return result
