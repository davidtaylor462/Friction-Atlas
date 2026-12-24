"""Where friction sits and which patterns connect."""

from typing import get_args
from uuid import UUID

import numpy as np
from fastapi import APIRouter, HTTPException, Query

from app import insight
from app.agents.extraction import Stage
from app.db.session import TenantDb, TenantSession
from app.schemas import FrictionMap

router = APIRouter()

NOT_STATED = "Not stated"


def related_patterns(db: TenantDb, pattern: dict) -> list[dict]:
    rows = db.conn.execute(
        "select f.id, f.title, f.status, e.submitter_key, e.affected_service as service,"
        " a.journey_stage, a.embedding::real[] as vector from atlas.friction_patterns f"
        " join atlas.pattern_experiences p on p.pattern_id = f.id and p.kind = 'member'"
        " join atlas.experiences e on e.id = p.experience_id"
        " join atlas.experience_analyses a on a.experience_id = e.id where f.project_id = %s",
        (pattern["project_id"],),
    ).fetchall()
    grouped: dict = {}
    for row in rows:
        grouped.setdefault(row["id"], []).append(row)
    profiles = {
        key: insight.Profile(
            key,
            members[0]["title"],
            members[0]["status"],
            {m["submitter_key"] for m in members if m["submitter_key"]},
            {m["service"] for m in members if m["service"]},
            {m["journey_stage"] for m in members},
            np.mean([m["vector"] for m in members], axis=0),
        )
        for key, members in grouped.items()
    }
    base = profiles.get(pattern["id"])
    return insight.related(base, list(profiles.values())) if base else []


@router.get("/projects/{project_id}/map", response_model=FrictionMap)
def friction_map(
    project_id: UUID,
    category: str = Query("", max_length=200),
    db: TenantDb = TenantSession,
):
    if not db.conn.execute("select 1 from atlas.projects where id = %s", (project_id,)).fetchone():
        raise HTTPException(404, "project_not_found")
    rows = db.conn.execute(
        "select coalesce(e.affected_service, %(none)s) as service, a.journey_stage as stage,"
        " a.severity, e.submitter_key, a.data->>'friction_category' as category,"
        " f.id as pattern_id, f.title, f.status"
        " from atlas.experiences e join atlas.experience_analyses a on a.experience_id = e.id"
        " join atlas.pattern_experiences p on p.experience_id = e.id and p.kind = 'member'"
        " join atlas.friction_patterns f on f.id = p.pattern_id"
        " where e.project_id = %(project)s order by e.id",
        {"project": project_id, "none": NOT_STATED},
    ).fetchall()
    cells: dict = {}
    for r in rows:
        if category and r["category"] != category.replace("\x00", ""):
            continue
        cell = cells.setdefault(
            (r["service"], r["stage"]), {"severity": [], "people": set(), "patterns": {}}
        )
        cell["severity"].append(r["severity"])
        if r["submitter_key"]:
            cell["people"].add(r["submitter_key"])
        cell["patterns"][r["pattern_id"]] = {
            "id": r["pattern_id"],
            "title": r["title"],
            "status": r["status"],
        }
    order = list(get_args(Stage))
    return {
        "services": sorted({service for service, _ in cells}),
        "stages": sorted({stage for _, stage in cells}, key=order.index),
        "categories": sorted({r["category"] for r in rows if r["category"]}),
        "cells": [
            {
                "service": service,
                "stage": stage,
                "reports": len(cell["severity"]),
                "people": len(cell["people"]),
                "severity": round(sum(cell["severity"]) / len(cell["severity"]), 2),
                "patterns": list(cell["patterns"].values()),
            }
            for (service, stage), cell in sorted(cells.items())
        ],
    }
