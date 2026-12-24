import type { Source } from "@/lib/api";

const LABEL = { queued: "Waiting", processing: "Processing", ready: "Ready", failed: "Failed" };
const COLOR = {
  queued: "text-muted-foreground",
  processing: "text-primary",
  ready: "text-success",
  failed: "text-destructive",
};

export function SourceStatus({ source }: { source: Source }) {
  const { processing_status: status, processed, total, record_count } = source;
  return (
    <div className="grid gap-1 text-sm">
      <span role="status" className={`font-medium ${COLOR[status]}`}>
        {source.stale ? "Stopped responding" : LABEL[status]}
        {status === "ready" && ` · ${record_count} record${record_count === 1 ? "" : "s"}`}
        {status === "processing" && !source.stale && total > 0 && ` · ${processed} of ${total}`}
      </span>
      {status === "processing" && !source.stale && total > 0 && (
        <progress className="h-1.5 w-40" value={processed} max={total} />
      )}
      {source.error && <span className="text-destructive">{source.error}</span>}
    </div>
  );
}
