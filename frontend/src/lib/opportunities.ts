export type Opportunity = {
  id: string;
  investigation_id: string;
  project_id: string;
  pattern_title: string;
  status: "proposed" | "accepted" | "dismissed";
  stale: boolean;
  title: string;
  action: string;
  expected_benefit: string;
  responsible: string;
  resources: string;
  risks: string;
  measurement: string;
  impact: string;
  complexity: string;
  cost: string;
  time: string;
  based_on: string[];
  people_affected: number;
  evidence_strength: string;
  score: number;
};

export type OpportunityState = {
  status: "queued" | "running" | "completed" | "failed" | "stalled" | null;
  error: string | null;
  items: Opportunity[];
};

export function proposalProgress({ status, error, items }: OpportunityState) {
  if (status === "queued") return { busy: true, text: "Waiting to start…" };
  if (status === "running") return { busy: true, text: "Writing proposals…" };
  if (status === "stalled") {
    return { busy: false, text: "Writing proposals stopped part-way. Start it again." };
  }
  if (status === "failed") return { busy: false, text: error ?? "Writing proposals failed." };
  return { busy: false, text: items.length ? "" : "No proposals yet." };
}
