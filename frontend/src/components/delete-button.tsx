"use client";

import { useState } from "react";

import { ErrorNotice } from "@/components/states";
import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";
import { deletionSummary, type DeletionCounts } from "@/lib/governance";

/** Deletes in two steps: first shows what will go, then asks. */
export function DeleteButton({
  path,
  what,
  label = "Delete",
  onDeleted,
}: {
  path: string;
  what: string;
  label?: string;
  onDeleted: () => void;
}) {
  const [counts, setCounts] = useState<DeletionCounts>();
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);

  async function run(step: () => Promise<void>) {
    setBusy(true);
    setError(undefined);
    try {
      await step();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid justify-items-start gap-2">
      {counts ? (
        <div role="group" aria-label={`Delete ${what}`} className="grid max-w-md gap-2 text-sm">
          <p className="break-words">
            Delete {what}? {deletionSummary(counts)} This cannot be undone. Files already
            downloaded are not affected.
          </p>
          <div className="flex gap-2">
            <Button
              variant="destructive"
              size="sm"
              disabled={busy}
              onClick={() =>
                run(async () => {
                  await apiFetch(path, { method: "DELETE" });
                  onDeleted();
                })
              }
            >
              Delete permanently
            </Button>
            <Button variant="outline" size="sm" disabled={busy} onClick={() => setCounts(undefined)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <Button
          variant="outline"
          size="sm"
          disabled={busy}
          onClick={() => run(async () => setCounts(await apiFetch(`${path}/deletion`)))}
        >
          {label}
        </Button>
      )}
      {error && <ErrorNotice message={error} />}
    </div>
  );
}
