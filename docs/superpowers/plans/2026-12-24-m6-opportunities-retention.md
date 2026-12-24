# Milestone 6: Deletion, Retention, Settings, Map and Opportunities

> Executed natively (superpowers:executing-plans), test-first, on `main`. The user commits.

**Spec:** `docs/superpowers/specs/2026-12-23-friction-atlas-design.md` (done when: deleting a
source removes its derived data; brief §7, §10)

## Global constraints

- Deletion is admin-only, shows what will go, and is audited without content.
- Nothing about a person is inferred; no individual is scored.
- A relationship or a recommendation is never presented as a cause or a verified fact.
- Migration `20261224000005_governance.sql`; earlier migrations are not edited.

## Rules

**Deleting a source** removes its file, records, originals, analyses and embeddings; patterns
with a member from it; every investigation that read or quoted one of its records, with reviews,
reports and opportunities; and the saved model answers that could repeat its words. Deleting a
project removes everything in it. Refused (`409 deletion_busy`) while a job is running.

**Retention** is a number of days since upload, off by default. Saving a period that would delete
existing sources needs the count confirmed. An hourly worker task applies it.

**Members:** an admin invites an email with a role; the invitee accepts after signing in. The last
admin cannot be removed or demoted.

**Project settings:** score weights (priorities recalculate at once) and the number of people
needed to call a problem recurring (applies at the next analysis).

**Related patterns:** computed in code from shared identified people, similar wording, or the same
service and journey stage, with the reason shown.

**Map:** service by journey stage, counts of friction reports and average severity, per project.

**Opportunities:** proposed by Claude for an approved investigation only; each must cite approved
findings; ranked in code; a person marks each accepted or dismissed.

## Review Focus

- Any words of a deleted source left anywhere in the database or storage.
- Deleting while a job runs, or a job starting while deletion runs.
- Retention deleting more than the person confirmed, or another organization's data.
- Invitations: joining an organization one was not invited to; escalating one's own role.
- An opportunity surviving as current after its report stops being approved.

## Tasks

- [x] **1. Deletion and retention.** `app/deletion.py`, `app/api/governance.py`, `storage.delete`,
  worker beat task.
- [x] **2. Settings, members, invitations.** `app/api/settings.py`.
- [x] **3. Related patterns and map.** `app/insight.py`, `app/api/insight.py`.
- [x] **4. Opportunities.** `app/agents/opportunity.py`, `app/opportunity.py` (rank, job),
  `app/api/opportunities.py`.
- [x] **5. Web.** Delete controls, `/settings`, invitations, related list, map, `/opportunities`.
- [x] **6. Docs, end-to-end, independent review.**

## Rulings

- Deleting a source deletes affected investigations, approved ones included, instead of blanking
  them: their AI text can repeat the source. Cost: reviewed work is lost; files already
  downloaded are not reached.
- Retention counts from upload date, not the date an experience happened. Cost: old events
  uploaded late are kept longer.
- No interventions table or impact monitoring: the spec puts them after the MVP.
- No geographic map: the spec puts geography later.
