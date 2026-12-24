export type Role = "admin" | "analyst" | "viewer";

export type DeletionCounts = {
  sources: number;
  records: number;
  patterns: number;
  investigations: number;
  reports: number;
};

export type Settings = {
  organization: { name: string; industry: string; retention_days: number | null };
  members: { id: string; name: string; email: string; role: Role }[];
  invitations: { id: string; email: string; role: Role; code: string; expires_at: string }[];
  ai: { configured: boolean; model: string };
};

export type ProjectSettings = {
  weights: Record<string, number>;
  min_independent: number;
};

const NAMES: [keyof DeletionCounts, string, string][] = [
  ["sources", "data source", "data sources"],
  ["records", "record", "records"],
  ["patterns", "friction pattern", "friction patterns"],
  ["investigations", "investigation", "investigations"],
  ["reports", "report", "reports"],
];

export function deletionSummary(counts: DeletionCounts) {
  const parts = NAMES.filter(([key]) => counts[key]).map(
    ([key, one, many]) => `${counts[key]} ${counts[key] === 1 ? one : many}`,
  );
  if (!parts.length) return "Nothing else depends on this.";
  const last = parts.pop();
  return `This permanently removes ${parts.length ? `${parts.join(", ")} and ` : ""}${last}.`;
}

/** Days to keep uploads, or null to keep them until someone deletes them. */
export const retentionDays = (value: string) => (value.trim() ? Number(value) : null);
