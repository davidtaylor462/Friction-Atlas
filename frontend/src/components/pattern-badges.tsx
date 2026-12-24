import { statusLabel, type Pattern } from "@/lib/patterns";

export function PatternBadges({ pattern }: { pattern: Pattern }) {
  return (
    <p className="flex flex-wrap gap-2 text-xs">
      <span className="rounded-full border px-2 py-0.5 font-medium">{statusLabel(pattern.status)}</span>
      {pattern.high_priority && (
        <span className="rounded-full border border-primary px-2 py-0.5 font-medium text-primary">
          High priority
        </span>
      )}
      <span className="rounded-full border px-2 py-0.5">Evidence: {pattern.evidence_strength}</span>
      <span className="rounded-full border px-2 py-0.5">Confidence: {pattern.confidence}</span>
    </p>
  );
}
