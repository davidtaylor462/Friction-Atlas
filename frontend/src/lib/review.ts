export type Review = {
  item_key: string | null; // null: the investigation as a whole
  decision: "approve" | "edit" | "reject";
  statement: string | null;
  note: string;
  reviewer: string | null;
  created_at: string;
};

export const latestFor = (reviews: Review[], key: string | null) =>
  reviews.find((r) => r.item_key === key);

const DONE = { approve: "Approved", edit: "Reworded", reject: "Rejected" };

export const reviewLabel = (r: Review) =>
  `${DONE[r.decision]} by ${r.reviewer ?? "a former member"}`;

/** Mirrors the server's rule, so the screen can say why approval is not yet possible. */
export function approvalBlocker(
  keys: string[],
  reviews: Review[],
  outcome: string | null,
  note: string,
  evidenceLost = false,
): string | null {
  if (evidenceLost) {
    return "Something the AI read has been deleted. Investigate again to report on this.";
  }
  const left = keys.filter((key) => !latestFor(reviews, key)).length;
  if (left) return `Decide on every item first (${left} left).`;
  if (latestFor(reviews, "p")?.decision === "reject") {
    return "A report needs the problem statement: approve or reword it.";
  }
  if (outcome === "rejected" && !note.trim()) {
    return "Add a note: the AI verification rejected this investigation.";
  }
  return null;
}
