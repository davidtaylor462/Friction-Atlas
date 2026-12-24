# ruff: noqa: F811 - fixtures are imported by name
from tests.helpers import new_org
from tests.integration.test_analysis import analyze, claude, csv, owner, patterns, upload  # noqa: F401

DATA = csv(
    *[f"The requirements were wrong for case {n},u{n},Permits" for n in range(5)],
    *[f"My status is unknown in case {n},u{n},Permits" for n in range(3)],
    "Thank you for the quick help,u8,Parks",
)


def test_related_patterns_give_reasons_and_claim_no_cause(client, owner, claude):
    auth, project = owner
    upload(client, auth, project, DATA)
    analyze(client, auth, project)
    first, second = patterns(client, auth, project)
    detail = client.get(f"/patterns/{first['id']}", headers=auth).json()
    (link,) = detail["related"]
    assert link["id"] == second["id"]
    assert "3 identified people report both." in link["reasons"]
    assert not any("cause" in reason.lower() for reason in link["reasons"])


def test_map_counts_friction_by_service_and_stage(client, owner, claude):
    auth, project = owner
    upload(client, auth, project, DATA)
    analyze(client, auth, project)
    grid = client.get(f"/projects/{project}/map", headers=auth).json()
    assert grid["services"] == ["Permits"] and grid["stages"] == ["apply"]
    (cell,) = grid["cells"]
    assert (cell["reports"], cell["people"], cell["severity"]) == (8, 5, 3.0)
    assert len(cell["patterns"]) == 2 and grid["categories"] == ["other"]
    none = client.get(f"/projects/{project}/map?category=billing", headers=auth).json()
    assert none["cells"] == [] and none["categories"] == ["other"]
    assert client.get(f"/projects/{project}/map", headers=new_org(client)).status_code == 404


def test_the_map_counts_only_reports_that_are_in_a_pattern(client, owner, claude):
    auth, project = owner
    resubmitted = b"\nThe requirements were wrong again,u0,Housing"
    upload(client, auth, project, DATA + resubmitted)
    analyze(client, auth, project)
    grid = client.get(f"/projects/{project}/map", headers=auth).json()
    assert grid["services"] == ["Permits"]
    assert [c["reports"] for c in grid["cells"]] == [8]
