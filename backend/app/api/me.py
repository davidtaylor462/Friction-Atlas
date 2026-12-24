from fastapi import APIRouter, HTTPException
from psycopg.errors import ForeignKeyViolation, UniqueViolation

from app.core.config import settings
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
    invitations = []
    if not organization and who.email:
        invitations = db.conn.execute(
            "select * from atlas.my_invitations(%s)", (who.email,)
        ).fetchall()
    return {**result, "organization": organization, "invitations": invitations}


@router.post("/organizations", status_code=201)
def register_organization(body: OrganizationCreate, db: UserDb = UserSession):
    if not db.org_id and not settings.signup_open:
        raise HTTPException(403, "signup_closed")
    email = db.identity.email
    asked = body.decline_invitations or db.org_id or not email
    if not asked and db.conn.execute("select 1 from atlas.my_invitations(%s)", (email,)).fetchone():
        raise HTTPException(409, "invitation_waiting")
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
