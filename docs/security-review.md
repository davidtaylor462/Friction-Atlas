# Security review, 2026-12-24

An independent AI reviewer (Claude Opus) read the whole application as committed at `73ddc6c`
(milestones 1 to 6). The fixes below were written afterwards, each with a failing test first. **The
fixes have not been re-reviewed, and no person has audited the code.** Nothing was tested against a
hosted deployment.

No critical finding. No way for one organization to read another's data was found.

## Fixed

| ID | Severity | Finding | Fix | What remains |
|---|---|---|---|---|
| H1 | High | Surnames that are also places (Park, Hall) were not redacted | A place word is exempt only after "the" on the same line | "the Maria Gonzalez office" is still not redacted; some place names become `[NAME]`. Records loaded earlier keep the old redaction |
| H2 | High | Headers of unused CSV columns were stored unredacted | Stored headers are redacted | Rows stored earlier are not cleaned |
| H3 | High | Anyone who signed up could spend without limit on the Claude API | New organizations closed when hosted; daily token budget; job caps | A running job can pass the budget; simultaneous starts can pass the caps slightly |
| H4 | High | An invitation could be claimed by whoever registered the address | A code, a 7-day expiry, and confirmed email required when hosted | The code is only as private as the way you send it |
| M1 | Medium | A few slow requests could use every database connection | Pool of 20; 4 uploads to storage at once | A connection is still held during storage and PDF work |
| M2 | Medium | One organization could fill the shared queues | Cap on jobs per organization | No fair scheduling between organizations; the PDF time limit is checked between pages |
| M3 | Medium | A crafted DOCX could use very large amounts of memory | Limit on XML tags; container memory limits | |
| M4 | Medium | A CSV with huge headers could exhaust the worker | 200-column limit | |
| M5 | Medium | Retention did not run without an administrator | It runs as a system user | |
| M7 | Medium | A deployment could start with the public database password | Startup refuses it | |
| M8 | Medium | The database connection did not verify the server | Startup requires `sslmode=verify-full` or `verify-ca` | |
| M9 | Medium | No security headers on the web app | Frame, content-type, referrer and transport headers | No `script-src` or `connect-src` policy (open) |
| L3 | Low | API documentation was public | Off when hosted | |
| L5 | Low | A NUL character in a model answer broke saving it | Removed from answers | |

The review also found that the file storage bucket existed only in local configuration, so every
upload on a hosted project would have failed. A migration now creates it.

## Open

| ID | Finding | Why it is open, and what limits it |
|---|---|---|
| M6 | Uploaded text can influence how other records in the same batch are judged | Inherent in analysing untrusted text together. The models have no tools that write, quotes are checked against the records, and a person approves each report. **Treat findings from sources the public can write to with caution** |
| M9 | No script or connection content policy | Needs per-request nonces in the web app |
| L1 | Values in reference columns are mostly not redacted | Do not map a column holding personal data as a reference |
| L2 | Redaction misses some forms: written-out birth dates, IPv6, "(at)" addresses, names in a service column or file name | Check uploads before adding them. Redaction reduces personal data; it does not guarantee removal |
| L4 | A stored file can be left behind if the upload reply times out or saving fails | |
| L6 | An invitation shows only the organization's name, so it can be imitated | Accept only invitations you expect |
| L7 | An upload's body is read before the caller is checked | Limit requests in the reverse proxy |
| L8 | 8-character passwords locally, no second factor, no reset screen | Raise the minimum in Supabase |
| L9 | An advisory against Pillow 13.0.0 (reported by the reviewer as CVE-2026-137940) | The affected `ImageMath` module is not used. Update when a fixed version is available |
| | Redis has no password | Not published by the Compose file; keep it that way |

`pnpm audit` was clean. The redaction language model package (`en-core-web-lg`) was not audited.

## Smaller issues noted while building

**Analysis and investigation**

- Token counts can be low after a failed or retried call, and a failed run records none. A usable
  answer from a fallback model can be rejected.
- The audit log leaves out search results. The sensitive-data flag is stored but unused, and
  categories are not checked. A merged pattern keeps the first group's title and ratings.
- Very long records can make a request too large. An empty search for contrary evidence counts as
  done. Short or mid-word quotes can pass the quote check.
- Running analysis again during an investigation can fail or duplicate it. The dashboard counts
  stalled investigations. One database constraint is unused.
- A failed embedding model download wastes a model call. The evaluation does not check duplicates
  directly.

**Review and reports**

- An out-of-date page can overwrite a colleague's rewording. A report does not say whether a removed
  item was a rival cause. A dropped connection loses typed text.
- Errors appear far from the button pressed, and a fast double click can falsely report that someone
  else made a change.
- The dashboard can say "Approved" after a deletion, and "Approved findings" includes possible causes.

**Deletion and retention**

- A surviving pattern may paraphrase a deleted record.
- Deletion can remove more than its preview showed. A partly failed project deletion can leave
  files until it is retried.
- Changing weights during an analysis can be overwritten. Starting an investigation during a
  deletion can fail with a server error.
- A slow proposal call can be cut off and billed up to three times.
