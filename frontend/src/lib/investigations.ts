import type { Review } from "./review";

export type InvestigationSummary = {
  id: string;
  project_id: string;
  pattern_id: string | null;
  pattern_title: string;
  status: "queued" | "running" | "completed" | "failed";
  stage: string;
  outcome: "needs_review" | "rejected" | null;
  review_status: "in_review" | "approved" | "rejected" | null;
  error: string | null;
  stale: boolean;
  created_at: string;
};

export type Citation = {
  item_key: string;
  stance: "supports" | "contradicts";
  quote: string;
  valid: boolean;
  problem: string;
  text: string | null;
  location: string | null;
  source_id: string | null;
  source_name: string | null;
  source_kind: "experiences" | "document" | null;
};

type Verdict = "supported" | "overstated" | "unsupported" | "not_checked";

type Item = { key: string; statement: string; verdict: Verdict; note: string };

export type Investigation = InvestigationSummary & {
  pattern_description: string;
  warnings: string[];
  input_tokens: number;
  output_tokens: number;
  citations: Citation[];
  reviews: Review[];
  revision: number;
  report_version: number | null;
  evidence_lost: boolean;
  report: {
    problem: Item;
    findings: (Item & { kind: "fact" | "observation" | "inference" })[];
    hypotheses: (Item & {
      confidence: "low" | "moderate" | "high";
      confidence_reasons: string[];
      missing_evidence: string[];
    })[];
    unknowns: string[];
    questions: string[];
    verification: {
      contradictions_ignored: boolean;
      contradiction_note: string;
      alternatives_considered: boolean;
      sample_note: string;
      decision: "accept" | "revise" | "reject";
    };
    sample: {
      reports: number;
      independent_people: number;
      without_id: number;
      reports_in_project: number;
      note: string;
    };
  } | null;
};

export function investigationStatus(
  i: Pick<InvestigationSummary, "status" | "outcome" | "stale"> &
    Partial<Pick<InvestigationSummary, "review_status">>,
) {
  if (i.stale) return "Stopped responding";
  if (i.status === "queued") return "Waiting for the analysis worker";
  if (i.status === "running") return "Running";
  if (i.status === "failed") return "Failed";
  if (i.review_status === "approved") return "Approved";
  if (i.review_status === "rejected") return "Rejected by a reviewer";
  if (i.review_status === "in_review") return "Review started";
  return i.outcome === "rejected" ? "Rejected by verification" : "Awaiting human review";
}

const VERDICTS: Record<Verdict, string> = {
  supported: "AI check: supported by the quotes",
  overstated: "AI check: says more than the quotes show",
  unsupported: "Unsupported",
  not_checked: "Not checked",
};

export const verdictLabel = (verdict: Verdict) => VERDICTS[verdict];

export function citationsFor<T extends { item_key: string; stance: string }>(
  citations: T[],
  key: string,
  stance: string,
) {
  return citations.filter((c) => c.item_key === key && c.stance === stance);
}
