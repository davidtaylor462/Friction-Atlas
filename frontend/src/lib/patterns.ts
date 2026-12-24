import type { RelatedPattern } from "./insight";
import type { InvestigationSummary } from "./investigations";

export type Pattern = {
  id: string;
  project_id: string;
  title: string;
  description: string;
  category: string;
  status: "recurring" | "independence_unknown" | "emerging";
  frequency: number;
  independent_submitters: number;
  unknown_independence: number;
  severity: number;
  scores: Record<string, number | null>;
  priority: number;
  high_priority: boolean;
  evidence_strength: "low" | "moderate" | "high";
  confidence: "low" | "moderate" | "high";
  confidence_reasons: string[];
  services: string[];
  journey_stages: string[];
};

export type PatternDetail = Pattern & {
  related: RelatedPattern[];
  investigations: InvestigationSummary[];
  experiences: {
    id: string;
    text: string;
    summary: string;
    location: string;
    source_id: string;
    source_name: string;
    service: string | null;
    occurred_on: string | null;
    has_submitter: boolean;
    kind: "member" | "duplicate";
  }[];
};

export type AnalysisState = {
  configured: boolean;
  record_count: number;
  analyzed_count: number;
  run: {
    status: "queued" | "running" | "completed" | "failed";
    stage: string;
    processed: number;
    total: number;
    error: string | null;
    stale: boolean;
    warnings: string[];
    input_tokens: number;
    output_tokens: number;
    skipped_count: number;
    pattern_count: number;
    updated_at: string;
  } | null;
};

const STATUS = {
  recurring: "Recurring",
  independence_unknown: "Independence unknown",
  emerging: "Isolated or emerging",
};

export const statusLabel = (status: Pattern["status"]) => STATUS[status];

const SCORES: Record<string, string> = {
  frequency: "Frequency",
  severity: "Severity (AI-rated)",
  reach: "Reach across services",
  persistence: "Persistence",
  actionability: "Actionability (AI-rated)",
  equity: "Equity impact",
};

export function requestEstimate(pending: number) {
  if (!pending) return "No new experiences to read.";
  const requests = Math.ceil(pending / 10); // the server reads ten at a time
  const noun = requests === 1 ? "request" : "requests";
  return `About ${requests} ${noun} to read new experiences, plus grouping.`;
}

export function scoreRows(scores: Pattern["scores"]) {
  return Object.entries(SCORES)
    .filter(([key]) => key in scores)
    .map(([key, label]) => {
      const value = scores[key];
      return { label, value: value === null ? "Not assessed" : `${Math.round(value * 100)} / 100` };
    });
}

export function submitters(p: Pick<Pattern, "independent_submitters" | "unknown_independence">) {
  const people = `${p.independent_submitters} ${p.independent_submitters === 1 ? "person" : "people"}`;
  const unknown = p.unknown_independence;
  if (!unknown) return people;
  return `${people} + ${unknown} ${unknown === 1 ? "report" : "reports"} without an ID`;
}
