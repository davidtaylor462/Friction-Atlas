# Friction Atlas: MVP design and implementation plan

Date: 2026-12-23. Status: **proposed, awaiting approval**.

## 1. Intent

Help an institution (first: municipal public services) find recurring problems hidden in fragmented experiences, and investigate them with traceable evidence.

The MVP proves one thing: from mixed input, the system finds a recurring problem that spans services, separates it from isolated incidents, and shows the evidence for and against each possible cause.

**Not goals:** chatbot, sentiment dashboard, complaint summarizer, any scoring of individuals, automatic decisions or publication.

## 2. Starting point

The repository holds one commit with a README on `main`. Everything is new.

Available on this machine: Python 3.12, uv, Node 24, pnpm, Docker, Redis, Supabase CLI. No Anthropic credential is set up.

## 3. Approaches

| Approach | Trade-off |
|---|---|
| **A. Fixed pipeline in code, one Claude call or bounded tool loop per step (chosen proposal)** | Auditable, testable, predictable cost. Less exploratory. |
| B. One autonomous agent that decides each step | Flexible, but hard to audit and test. The brief argues against it. |
| C. Anthropic-hosted agents (Managed Agents) | Less loop code, but tenant data and tools move outside our own access controls. |

## 4. Decisions that change or fill gaps in the brief

| Topic | Gap | Proposal |
|---|---|---|
| Embeddings | The Claude API has no embeddings endpoint. | Local model (`fastembed`, `bge-small-en-v1.5`): no extra key, text stays on our server, English only. Alternative: Voyage AI, a second external processor. |
| Independent people | The schema cannot tell repeat submitters apart. | Add `submitter_key` (keyed hash) and `duplicate_group_id`. With no submitter ID in the source, show "independence unknown". |
| Registration | Acceptance criteria require it; no route exists. | Add `/register`. |
| `/map` | Listed as a core page, but geographic maps are "Later". | A service × journey stage × category grid. Geography later. |
| Quote citations | Claude's built-in citations cannot be combined with structured output. | Agents return record IDs and exact quotes; code rejects any quote not found in the cited record. |
| Equity score | Sensitive traits must not be inferred. | Use only group fields the organization supplies; otherwise "not assessed". |
| Confidence | A model-reported percentage is not interpretable. | Low / moderate / high, with listed reasons and counts computed in code. |
| Modules | Relationship and Impact agents are not in the essential list. | Relationship: a simple related-patterns list in M6. Impact Monitoring: after the MVP. No navigation to unbuilt features. |

## 5. Architecture

```
Next.js ──> FastAPI ──> PostgreSQL + pgvector (Supabase)
               │
               └──> Redis ──> Celery worker ──> Claude API
                                   └──> local embeddings, redaction
```

- **Auth and files:** Supabase Auth and Storage, run locally through the Supabase CLI. The API verifies the token.
- **Migrations:** plain SQL through the Supabase CLI, so access policies are readable in one place.
- **Isolation:** every tenant table carries `organization_id`. API and worker connect as a role that cannot bypass row-level security, and set the organization per transaction. Composite foreign keys stop cross-organization links.
- **Redaction:** Microsoft Presidio plus pattern rules, run locally before any AI call. Raw text is readable by admins only. Automated redaction misses things, so the UI says so.
- **Models:** `claude-opus-5-6` for every agent, each configurable. `claude-haiku-5-5` is a much cheaper option for extraction, to adopt only if the evaluation shows equal quality. Opus 5.6 requires 30-day data retention.
- **API handling:** validated structured outputs; refusals and schema failures are recorded as failed runs with server-side fallback enabled; no result is ever substituted.

### Folder structure

```
backend/
  app/{api,core,db,models,schemas}
  app/agents/{extraction,discovery,investigation,verification,opportunity,relationship}
  app/{ingestion,redaction,embeddings,scoring,worker}
  tests/{unit,integration,isolation}
  evals/
frontend/
  src/{app,components,lib}
  tests/
supabase/{config.toml,migrations}
demo/        synthetic records, documents, answer key
docs/
```

### Database

The brief's tables, plus:

- `documents`, `document_chunks`: uploaded text with page or row position and embedding.
- `jobs`: background progress and errors.
- `agent_runs`: model, prompt version, input IDs, output, tokens, status.
- `hypotheses`, `reviews`: competing causes; verifier and human decisions.
- `reports`: versioned, published only after human approval.

## 6. How discovery and investigation work

1. **Ingest:** parse CSV, TXT, PDF, DOCX; validate; redact; keep file and row or page.
2. **Extract:** one structured record per experience.
3. **Deduplicate:** exact hash, then near-match with the same submitter.
4. **Group:** embedding similarity decides which records are read together, across services, without excluding any; Claude forms the groups and leaves out what does not belong. Shared keywords alone never merge.
5. **Threshold:** a pattern needs at least 5 independent submitters (configurable; my starting value). Smaller groups show as "isolated or emerging".
6. **Investigate:** Claude searches experiences and documents through read-only tools, including a separate search for contradicting evidence, and returns at least two hypotheses.
7. **Verify:** code checks that IDs and quotes exist. A separate Claude call, without the investigator's reasoning, judges support and overreach, and can reject.
8. **Review:** a person approves, edits or rejects.

Each item is labeled fact, observation, inference, hypothesis or unknown. Uploaded text is treated as data: agents have no tools that change anything.

**Scoring:** frequency, severity, reach, persistence, actionability and equity are shown separately and weighted per project. Evidence strength is a separate axis and gates the "high priority" label.

## 7. Milestones

| # | Delivers | Done when | Acceptance criteria |
|---|---|---|---|
| M1 | Repo, database, access policies, register/login, organizations, projects, audit log, empty dashboard | Two organizations cannot read each other's rows, by API or database | 1, 2, 14, 15 |
| M2 | Upload, parsing, redaction, provenance, job progress | Bad files give clear errors; known test identifiers are redacted | 3, 4 |
| M3 | Extraction, embeddings, deduplication, grouping, scoring, pattern pages | Demo evaluation passes (below) | 5–8 |
| M4 | Investigation, verification, evidence panels | A planted unsupported claim is rejected | 9–11 |
| M5 | Review workflow, report export (HTML and PDF), live dashboard | An approved finding exports with sources | 12, 13 |
| M6 | Opportunities, related patterns, grid map, settings, retention and deletion | Deleting a source removes its derived data | brief §7, §10 |
| M7 | End-to-end tests, security review, deployment docs | Clean setup from the README works | roadmap phase 6 |

Tests are written first within each milestone. Each ends with a summary, files changed, test results, open issues, run instructions and a commit message for you.

### Demo data and evaluation

100 synthetic records across the six categories, labeled synthetic, with at least five planted patterns, duplicates, isolated incidents, contradictions and thin evidence. An answer key, never loaded into the app, scores the output: all five patterns found, no isolated incident promoted to a pattern, duplicates not counted as people.

Unit tests use a fake Claude client. The evaluation uses the real API and costs money, so it runs only when asked. Passing on synthetic data does not show the method works on real data.

## 8. Needed from you

- **Before M3:** an Anthropic credential. Either install the `ant` CLI and run `ant auth login`, or put `ANTHROPIC_API_KEY` in an untracked `.env`.
- **Git:** you commit and push; the branch stays `main`.

## 9. Left to the builder

Library versions (checked at install), prompt wording, component layout within the brief's colors, and the deployment host (chosen in M7).
