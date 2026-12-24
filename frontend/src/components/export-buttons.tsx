"use client";

import { useState } from "react";

import { ErrorNotice } from "@/components/states";
import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";

export function ExportButtons({ investigationId }: { investigationId: string }) {
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);

  async function download(kind: "html" | "pdf") {
    setBusy(true);
    setError(undefined);
    try {
      const file = await apiFetch<Blob>(
        `/investigations/${investigationId}/report.${kind}`,
        {},
        "blob",
      );
      const link = document.createElement("a");
      link.href = URL.createObjectURL(file);
      link.download = `friction-report-${investigationId.slice(0, 8)}.${kind}`;
      link.click();
      // Some browsers read the file after the click has returned.
      setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  return (
    <div className="grid gap-2">
      <div className="flex flex-wrap gap-2">
        <Button size="sm" disabled={busy} onClick={() => download("pdf")}>
          Download PDF
        </Button>
        <Button size="sm" variant="outline" disabled={busy} onClick={() => download("html")}>
          Download HTML
        </Button>
      </div>
      {error && <ErrorNotice message={error} />}
    </div>
  );
}
