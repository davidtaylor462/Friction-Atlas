from uuid import UUID

from fastapi import APIRouter, HTTPException
from psycopg import sql

from app.db.session import TenantDb, TenantSession, require_role
from app.schemas import Project, ProjectCreate, ProjectUpdate

router = APIRouter(prefix="/projects")

COLUMNS = sql.SQL("id, name, description, industry, status, created_at")
Writer = require_role("admin", "analyst")


@router.get("", response_model=list[Project])
def list_projects(db: TenantDb = TenantSession):
    query = sql.SQL("select {} from atlas.projects order by created_at desc").format(COLUMNS)
    return db.conn.execute(query).fetchall()


@router.post("", response_model=Project, status_code=201)
def create_project(body: ProjectCreate, db: TenantDb = Writer):
    query = sql.SQL(
        "insert into atlas.projects (organization_id, name, description, industry)"
        " values (%s, %s, %s, %s) returning {}"
    ).format(COLUMNS)
    row = db.conn.execute(query, (db.org_id, body.name, body.description, body.industry)).fetchone()
    db.audit("project.created", "project", row["id"])
    return row


@router.get("/{project_id}", response_model=Project)
def get_project(project_id: UUID, db: TenantDb = TenantSession):
    query = sql.SQL("select {} from atlas.projects where id = %s").format(COLUMNS)
    row = db.conn.execute(query, (project_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "project_not_found")
    return row


@router.patch("/{project_id}", response_model=Project)
def update_project(project_id: UUID, body: ProjectUpdate, db: TenantDb = Writer):
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        return get_project(project_id, db)
    assignments = sql.SQL(", ").join(
        sql.SQL("{} = {}").format(sql.Identifier(key), sql.Placeholder(key)) for key in changes
    )
    query = sql.SQL("update atlas.projects set {} where id = %(id)s returning {}").format(
        assignments, COLUMNS
    )
    row = db.conn.execute(query, {**changes, "id": project_id}).fetchone()
    if row is None:
        raise HTTPException(404, "project_not_found")
    db.audit("project.updated", "project", project_id)
    return row
