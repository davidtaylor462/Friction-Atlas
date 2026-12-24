# M4 Investigation and verification Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkboxes.

**Goal:** Investigate a friction pattern, offer competing explanations with their evidence, and have an independent check flag or reject what the evidence does not support.

**Architecture:** An investigator with one read-only search tool (bounded loop) returns structured claims citing record IDs and exact quotes. Code checks every citation. A separate Claude call that sees only claims and cited texts judges them. Code then decides verdicts, confidence and outcome. Runs on the `analysis` queue.

**Spec:** `docs/superpowers/specs/2026-12-23-friction-atlas-design.md` §6 steps 6–7

## Global Constraints

- No commit, push or branch change.
- Only redacted text is sent; the UI says so before a run.
- At least two hypotheses, or the run fails. No substituted results.
- A quote that is not in the cited record, or a record the investigator was not shown, is invalid. A claim or hypothesis with no valid support is "unsupported" whatever the verifier says.
- What the verifier does not judge is "not checked", never "supported".
- Confidence is computed in code, with reasons. Outcome is `needs_review` or `rejected`; nothing is published.
- Items are labelled fact, observation, inference, hypothesis or unknown.
- Uploaded text reaches the model only as JSON data; the only tool reads.
- An investigation survives a later analysis that replaces its pattern.

## Interfaces

- `agents.client.Claude.run_tools(agent, system, payload, tools, handle, schema, effort, max_turns) -> Reply`
- `agents.investigation.investigate(claude, payload, search) -> Report`
- `agents.verification.verify(claude, payload) -> Review`
- `investigation.evidence.Library(records).search(query, source, purpose) -> list[dict]`
- `investigation.check.assess(report, review, library) -> (report dict, citations, outcome)`
- `POST /patterns/{id}/investigations`, `GET /investigations/{id}`, `GET /projects/{id}/investigations`

## Review Focus

1. Invented, altered or uncited quotes; citations of records never shown.
2. Text in a record or document that reads as instructions.
3. The model searches forever, calls the tool wrongly, refuses, or is cut off mid-loop.
4. A second click, a crash, or a re-analysis while investigating.
5. No documents uploaded, or too few people: the limits are stated, not hidden.

---

- [x] **Task 1: Tool loop** — `client.run_tools`, tests with a fake SDK (replay, turn limit, fallback blocks, refusal)
- [x] **Task 2: Agents, evidence and checking** — pure modules and unit tests, including the planted unsupported claim
- [x] **Task 3: Schema, job, API** — migration, isolation and integration tests
- [x] **Task 4: Web** — investigate button, `/investigations/[id]`, dashboard counts, browser flow
- [x] **Task 5: Evaluation** — `evals/verify.py` plants unsupported claims for the real verifier; run only when asked
- [x] **Task 6: Docs and review**

## Rulings

- Hypotheses live in `investigations.report`; citations are rows in `evidence_records`, so that
  deleting a source can find what depended on it. No separate `hypotheses` table.
- A "fact" cited only to people's reports is relabelled an observation.
- Search is in memory over stored embeddings; unanalyzed experiences are not searched, and the
  report says how many.
- Investigations are not cached or resumed; a crash restarts one, at most three times.
- Tasks 2 and 3 were written together with their tests; each safeguard was then removed on purpose
  to confirm a test fails.
- The verifier evaluation is unrun: no credential.
- After review: both Claude calls stream; deleting a source blanks its quotes and withdraws the
  verdicts that rested on them. `agent_runs.output` still holds quoted text; M6 retention must
  clear it.
