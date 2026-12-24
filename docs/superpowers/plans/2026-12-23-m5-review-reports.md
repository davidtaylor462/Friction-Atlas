# Milestone 5: Review, Report Export and Dashboard

> Executed natively (superpowers:executing-plans), test-first, on `main`. The user commits.

**Goal:** a person approves, rejects or rewords each finding; an approved investigation exports as
HTML and PDF with its sources; the dashboard shows real counts.

**Spec:** `docs/superpowers/specs/2026-12-23-friction-atlas-design.md` (criteria 12, 13)

## Global constraints

- Nothing is published or exportable without a person's approval.
- AI text, reviewer text and inference are always told apart. Contradicting evidence is kept.
- Reports state sampling limits, what is unproven, and source references.
- Admins and analysts review; any member of the organization reads and exports.
- Every review, approval and export is in the audit log. No new metric is hardcoded.

## Rules

- Items are the problem (`p`), findings (`f0`…) and hypotheses (`h0`…). Each gets `approve`,
  `edit` (needs a new statement) or `reject`. The latest decision wins; all are kept.
- An item with no quote that checks out cannot be approved or reworded into a report, only
  rejected (`409 no_evidence`).
- A reworded item keeps the AI's wording beside it and loses the AI verdict and confidence.
- Approval needs every item decided and the problem statement kept. An investigation the verifier
  rejected also needs a note. The request carries `revision` (number of decisions seen); a stale
  one is refused (`409 review_changed`).
- Any new decision after approval reopens the review.
- A report version stores statements and decisions, never quotes. Export reads quotes live. If
  anything either agent read is deleted, approval and export are refused (`409 evidence_deleted`).
- "Findings approved by a reviewer" counts findings and causes in currently approved reports.

## Review Focus

- Hostile text in a statement or quote (`<script>`, markdown, very long words) stays text.
- Two reviewers at once: one must not approve wording they have not seen.
- A source deleted after approval must not survive in an export.
- A viewer, or another organization, must not review; another organization must not export.
- Non-ASCII text (accents, Greek, Cyrillic) reads correctly in the PDF.

## Tasks

- [x] **1. Review API.** Migration `20261223000004_review.sql` (`reviews`, `reports`,
  `investigations.review_status`); `app/review.py` (pure rules); `POST
  /investigations/{id}/reviews`, `POST /investigations/{id}/decision`.
- [x] **2. Export.** `app/report/{document,html,pdf}.py`; `GET /reports`,
  `GET /investigations/{id}/report.html` and `.pdf`. One block list feeds both formats.
- [x] **3. Dashboard.** Analyzed experiences, approved findings, emerging and highest-priority
  patterns, recent investigations; stalled runs are not counted as in progress.
- [x] **4. Web.** Review controls on the investigation page, `/reports`, downloads, dashboard.
- [x] **5. Docs, end-to-end, independent review.**

## Rulings

- PDF uses `fpdf2` with bundled DejaVu Sans: WeasyPrint needs pango, which is not installed and
  would complicate setup. Cost if wrong: plainer PDFs; no CJK glyphs in PDF (HTML has them).
- Review is per item plus one approval, not a free-form report editor. Cost: a reviewer cannot
  add findings of their own.
- After review: AI notes and questions can repeat any record read, so losing one (not only a
  cited one) ends approval and export. Cost: re-running an investigation is paid.
- A rewording must differ from the AI's text, keeps the verdict on that text, and turns a finding
  into "Reviewer's statement".
