import uuid

import httpx

SUPABASE = "http://127.0.0.1:54321"
# The local stack's shared, public default key.
PUBLISHABLE = "sb_publishable_ACJWlzQHlZjBrEguHvfOxg_3BJgxAaH"
ORG = {"name": "Ada", "organization_name": "City of Test", "industry": "municipal"}


def sign_up() -> dict:
    r = httpx.post(
        f"{SUPABASE}/auth/v1/signup",
        headers={"apikey": PUBLISHABLE},
        json={"email": f"{uuid.uuid4().hex}@example.test", "password": "correct-horse-battery"},
    )
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def new_org(client) -> dict:
    auth = sign_up()
    assert client.post("/organizations", json=ORG, headers=auth).status_code == 201
    return auth


def new_project(client, auth, name="Permits") -> str:
    r = client.post("/projects", json={"name": name}, headers=auth)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def add_member(client, admin, owner: dict, role: str) -> dict:
    org_id = client.get("/me", headers=owner).json()["organization"]["id"]
    member = sign_up()
    me = client.get("/me", headers=member).json()
    admin.execute(
        "insert into atlas.users (id, organization_id, name, email, role) values (%s,%s,'M',%s,%s)",
        (me["id"], org_id, me["email"], role),
    )
    return member
