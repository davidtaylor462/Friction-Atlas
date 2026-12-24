# ruff: noqa: F811 - fixtures are imported by name
import io

import pytest
from pypdf import PdfReader

from tests.helpers import add_member, new_org
from tests.integration.test_analysis import claude, owner  # noqa: F401
from tests.integration.test_investigations import investigate, pattern  # noqa: F401

# The stand-in investigation: problem p, finding f0, cause h0, and h1 whose quote is invented.


@pytest.fixture
def done(client, pattern):
    auth, project, pattern_id = pattern
    return auth, project, investigate(client, auth, pattern_id)["id"]


def review(client, auth, inv, key, decision, **body):
    return client.post(
        f"/investigations/{inv}/reviews",
        headers=auth,
        json={"item_key": key, "decision": decision, **body},
    )


def decide(client, auth, inv, decision="approve", **body):
    if "revision" not in body:
        body["revision"] = get(client, auth, inv)["revision"]
    return client.post(
        f"/investigations/{inv}/decision", headers=auth, json={"decision": decision, **body}
    )


def get(client, auth, inv):
    return client.get(f"/investigations/{inv}", headers=auth).json()


def review_all(client, auth, inv):
    for key, decision in (("p", "approve"), ("f0", "approve"), ("h0", "approve"), ("h1", "reject")):
        r = review(client, auth, inv, key, decision)
        assert r.status_code == 200, r.text


def export(client, auth, inv, kind="html"):
    return client.get(f"/investigations/{inv}/report.{kind}", headers=auth)


def test_reviewing_and_approving_records_who_decided_what(client, done):
    auth, _, inv = done
    fresh = get(client, auth, inv)
    assert (fresh["review_status"], fresh["revision"], fresh["reviews"]) == (None, 0, [])

    result = review(client, auth, inv, "p", "approve").json()
    assert (result["review_status"], result["revision"]) == ("in_review", 1)
    assert decide(client, auth, inv).json()["detail"] == "undecided_items"

    review_all(client, auth, inv)
    approved = decide(client, auth, inv)
    assert approved.status_code == 200, approved.text
    assert (approved.json()["review_status"], approved.json()["report_version"]) == ("approved", 1)
    latest = {r["item_key"]: r for r in approved.json()["reviews"]}
    assert latest["h1"]["decision"] == "reject" and latest["h1"]["reviewer"] == "Ada"
    assert latest[None]["decision"] == "approve"
    actions = [a["action"] for a in client.get("/audit-logs", headers=auth).json()]
    assert actions[0] == "investigation.approved" and "review.recorded" in actions


def test_a_claim_without_evidence_cannot_be_approved_or_reworded_in(client, done):
    auth, _, inv = done
    for body in ({"decision": "approve"}, {"decision": "edit", "statement": "Too few staff"}):
        r = review(client, auth, inv, "h1", **body)
        assert (r.status_code, r.json()["detail"]) == (409, "no_evidence"), body
    assert review(client, auth, inv, "h1", "reject").status_code == 200


def test_bad_reviews_are_refused(client, done):
    auth, _, inv = done
    assert review(client, auth, inv, "h9", "approve").json()["detail"] == "item_not_found"
    for body in ({}, {"statement": "   "}, {"statement": "a\u0000b"}):
        assert review(client, auth, inv, "h0", "edit", **body).status_code == 422, body


def test_approval_needs_the_problem_and_a_current_view(client, done):
    auth, _, inv = done
    review_all(client, auth, inv)
    seen = get(client, auth, inv)["revision"]
    review(client, auth, inv, "h0", "edit", statement="Changed by a colleague")
    assert decide(client, auth, inv, revision=seen).json()["detail"] == "review_changed"
    review(client, auth, inv, "p", "reject")
    assert decide(client, auth, inv).json()["detail"] == "problem_required"


def test_overruling_a_verifier_rejection_needs_a_note(client, done, admin):
    auth, _, inv = done
    admin.execute("update atlas.investigations set outcome = 'rejected' where id = %s", (inv,))
    review_all(client, auth, inv)
    assert decide(client, auth, inv).json()["detail"] == "note_required"
    assert decide(client, auth, inv, note="I checked the files.").status_code == 200
    assert "I checked the files." in export(client, auth, inv).text


def test_a_rejected_investigation_cannot_be_exported(client, done):
    auth, _, inv = done
    r = decide(client, auth, inv, "reject", note="Wrong pattern")
    assert r.json()["review_status"] == "rejected"
    assert export(client, auth, inv).json()["detail"] == "not_approved"


def test_unfinished_work_cannot_be_reviewed_or_exported(client, done, admin):
    auth, _, inv = done
    assert export(client, auth, inv).json()["detail"] == "not_approved"
    admin.execute("update atlas.investigations set status = 'running' where id = %s", (inv,))
    r = review(client, auth, inv, "p", "approve")
    assert (r.status_code, r.json()["detail"]) == (409, "investigation_not_reviewable")


def test_export_carries_sources_and_keeps_reviewer_and_ai_apart(client, done):
    auth, _, inv = done
    review_all(client, auth, inv)
    review(client, auth, inv, "h0", "edit", statement="<script>alert(1)</script> ζήτημα é")
    assert decide(client, auth, inv).status_code == 200

    html = export(client, auth, inv)
    assert html.status_code == 200 and html.headers["content-type"].startswith("text/html")
    assert "attachment" in html.headers["content-disposition"]
    assert "<script>" not in html.text and "&lt;script&gt;" in html.text
    for expected in (
        "a.csv, row ",
        "The requirements were wrong",
        "Guidance differs between places",  # the AI's wording stays beside the reviewer's
        "Reworded by a reviewer",
        "nothing here is a proven cause",
        "may not represent everyone",
        "Approved by Ada",
        "1 item removed by the reviewer",
        "(UTC) · version 1",
        "was not found to be passed over",
    ):
        assert expected in html.text, expected
    assert "The offices are understaffed" not in html.text
    assert "there are not enough staff" not in html.text

    pdf = export(client, auth, inv, "pdf")
    assert pdf.headers["content-type"] == "application/pdf"
    text = " ".join(
        " ".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf.content)).pages).split()
    )
    for expected in ("ζήτημα é", "a.csv, row ", "Approved by Ada", "<script>alert(1)</script>"):
        assert expected in text, expected
    actions = [a["action"] for a in client.get("/audit-logs", headers=auth).json()]
    assert actions[:2] == ["report.exported", "report.exported"]


def test_a_new_decision_reopens_the_review(client, done):
    auth, _, inv = done
    review_all(client, auth, inv)
    decide(client, auth, inv)
    reopened = review(client, auth, inv, "f0", "reject").json()
    assert reopened["review_status"] == "in_review"
    assert export(client, auth, inv).json()["detail"] == "not_approved"
    again = decide(client, auth, inv).json()
    assert (again["review_status"], again["report_version"]) == ("approved", 2)


def test_deleted_evidence_blocks_export(client, done, admin):
    auth, project, inv = done
    review_all(client, auth, inv)
    decide(client, auth, inv)
    admin.execute("delete from atlas.data_sources where project_id = %s", (project,))
    r = export(client, auth, inv)
    assert (r.status_code, r.json()["detail"]) == (409, "evidence_deleted")
    assert get(client, auth, inv)["evidence_lost"] is True
    assert client.get("/reports", headers=auth).json()[0]["stale"] is True
    assert decide(client, auth, inv).json()["detail"] == "evidence_deleted"


def test_losing_an_uncited_record_the_ai_read_also_blocks(client, done, admin):
    # The AI's notes and questions can repeat words from anything it was shown.
    auth, project, inv = done
    review_all(client, auth, inv)
    decide(client, auth, inv)
    admin.execute(
        "delete from atlas.data_sources where project_id = %s and kind = 'document'", (project,)
    )
    assert get(client, auth, inv)["evidence_lost"] is True
    assert export(client, auth, inv).json()["detail"] == "evidence_deleted"
    assert client.get("/dashboard", headers=auth).json()["approved_findings"] == 0


def test_a_deletion_cannot_be_approved_past_from_an_open_page(client, done, admin):
    auth, _, inv = done
    review_all(client, auth, inv)
    seen = get(client, auth, inv)["revision"]
    admin.execute(
        "delete from atlas.experiences where id = (select e.id from atlas.investigations i,"
        " atlas.experiences e where i.id = %s and e.id = any(i.experience_ids) and e.id not in"
        " (select experience_id from atlas.evidence_records where experience_id is not null)"
        " limit 1)",
        (inv,),
    )
    r = decide(client, auth, inv, revision=seen)
    assert (r.status_code, r.json()["detail"]) == (409, "evidence_deleted")


def test_rewording_keeps_what_the_ai_said_against_its_own_wording(client, done, admin):
    auth, _, inv = done
    admin.execute(
        "update atlas.investigations set report = jsonb_set(jsonb_set(report,"
        " '{hypotheses,0,verdict}', '\"unsupported\"'),"
        " '{hypotheses,0,note}', '\"The records do not show this.\"') where id = %s",
        (inv,),
    )
    review_all(client, auth, inv)
    same = review(client, auth, inv, "h0", "edit", statement=" Guidance differs between places ")
    assert (same.status_code, same.json()["detail"]) == (409, "same_wording")
    review(client, auth, inv, "h0", "edit", statement="Guidance may differ")
    review(client, auth, inv, "f0", "edit", statement="Understaffing causes every delay")
    assert decide(client, auth, inv).status_code == 200
    html = export(client, auth, inv).text
    assert "Verdict on the AI&#x27;s wording: unsupported" in html
    assert "The records do not show this." in html
    assert "Reviewer&#x27;s statement: Understaffing causes every delay" in html
    assert "Observation: Understaffing" not in html


def test_reports_list_only_approved_work(client, done):
    auth, project, inv = done
    assert client.get("/reports", headers=auth).json() == []
    review_all(client, auth, inv)
    decide(client, auth, inv)
    (entry,) = client.get("/reports", headers=auth).json()
    assert (entry["investigation_id"], entry["version"], entry["stale"]) == (inv, 1, False)
    assert entry["project_id"] == project and entry["approved_by"] == "Ada"
    listed = client.get(f"/projects/{project}/investigations", headers=auth).json()
    assert listed[0]["review_status"] == "approved"


def test_roles_and_other_organizations(client, done, admin):
    auth, _, inv = done
    viewer = add_member(client, admin, auth, "viewer")
    analyst = add_member(client, admin, auth, "analyst")
    outsider = new_org(client)
    assert review(client, viewer, inv, "p", "approve").status_code == 403
    assert decide(client, viewer, inv, revision=0).status_code == 403
    assert review(client, outsider, inv, "p", "approve").status_code == 404
    assert decide(client, outsider, inv, revision=0).status_code == 404
    review_all(client, analyst, inv)
    assert decide(client, analyst, inv).status_code == 200
    assert export(client, viewer, inv).status_code == 200
    assert export(client, outsider, inv).status_code == 404
    assert export(client, outsider, inv, "pdf").status_code == 404
    assert client.get("/reports", headers=outsider).json() == []


def test_dashboard_counts_reviewed_work(client, done, admin):
    auth, _, inv = done
    before = client.get("/dashboard", headers=auth).json()
    assert before["analyzed_count"] == 8
    assert (before["approved_findings"], before["investigations_to_review"]) == (0, 1)
    assert [i["id"] for i in before["recent_investigations"]] == [inv]
    assert before["top_patterns"][0]["id"] and before["emerging_patterns"] == []

    review_all(client, auth, inv)
    decide(client, auth, inv)
    after = client.get("/dashboard", headers=auth).json()
    # f0 and h0; the problem statement is not a finding.
    assert (after["approved_findings"], after["investigations_to_review"]) == (2, 0)

    admin.execute(
        "update atlas.investigations set status = 'running',"
        " updated_at = now() - interval '1 hour' where id = %s",
        (inv,),
    )
    assert client.get("/dashboard", headers=auth).json()["investigations_active"] == 0
