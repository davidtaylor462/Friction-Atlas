from fastapi import APIRouter, HTTPException
from psycopg.errors import ForeignKeyViolation, UniqueViolation

from app.db.session import UserDb, UserSession
from app.schemas import Me, OrganizationCreate

router = APIRouter()


@router.get("/me", response_model=Me)
def me(db: UserDb = UserSession):
    who = db.identity
    result = {"id": who.user_id, "email": who.email, "name": who.name, "role": None}
    organization = None
    if db.org_id:
        row = db.conn.execute(
            "select name, role from atlas.users where id = %s", (who.user_id,)
        ).fetchone()
        result.update(name=row["name"], role=row["role"])
        organization = db.conn.execute(
            "select id, name, industry from atlas.organizations where id = %s", (db.org_id,)
        ).fetchone()
    return {**result, "organization": organization}


@router.post("/organizations", status_code=201)
def register_organization(body: OrganizationCreate, db: UserDb = UserSession):
    try:
        row = db.conn.execute(
            "select atlas.register_organization(%s, %s, %s, %s) as id",
            (db.identity.email, body.name, body.organization_name, body.industry),
        ).fetchone()
    except UniqueViolation as exc:
        raise HTTPException(409, "already_registered") from exc
    except ForeignKeyViolation as exc:
        # The token is still valid but its account has been deleted.
        raise HTTPException(401, "invalid_token") from exc
    return {"id": row["id"]}
