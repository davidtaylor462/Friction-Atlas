"use client";

import { useEffect, useState } from "react";

import { OpportunityCard } from "@/components/opportunity-card";
import { ErrorNotice, Loading } from "@/components/states";
import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";
import { proposalProgress, type OpportunityState } from "@/lib/opportunities";
import { useApi } from "@/lib/use-api";

export function ProposalPanel({
  investigationId,
  writer,
}: {
  investigationId: string;
  writer: boolean;
}) {
  const path = `/investigations/${encodeURIComponent(investigationId)}/opportunities`;
  const { data, error, loading, reload } = useApi<OpportunityState>(path);
  const [startError, setStartError] = useState<string>();
  const [starting, setStarting] = useState(false);
  const progress = data && proposalProgress(data);

  const busy = !!progress?.busy;
  useEffect(() => {
    if (!busy) return;
    const timer = setInterval(reload, 2000);
    return () => clearInterval(timer);
  }, [busy, reload]);

  async function start() {
    setStarting(true);
    setStartError(undefined);
    try {
      await apiFetch(path, { method: "POST" });
    } catch (e) {
      setStartError((e as Error).message);
    }
    reload();
    setStarting(false);
  }

  return (
    <>
      <p className="text-sm text-muted-foreground">
        AI proposals for people to weigh. Nothing is carried out automatically.
      </p>
      {loading && <Loading />}
      {error && <ErrorNotice message={error} onRetry={reload} />}
      {progress?.text && (
        <p role="status" className="text-sm">
          {progress.text}
        </p>
      )}
      {data?.items.map((item) => (
        <OpportunityCard key={item.id} item={item} writer={writer} onChanged={reload} />
      ))}
      {writer && data && !busy && (
        <Button className="justify-self-start" variant="outline" disabled={starting} onClick={start}>
          {data.items.length ? "Write proposals again" : "Propose improvements"}
        </Button>
      )}
      {startError && <ErrorNotice message={startError} />}
    </>
  );
}
