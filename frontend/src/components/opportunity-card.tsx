"use client";

import Link from "next/link";
import { useState } from "react";

import { ErrorNotice } from "@/components/states";
import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";
import type { Opportunity } from "@/lib/opportunities";

export function OpportunityCard({
  item,
  writer,
  linked = false,
  onChanged,
}: {
  item: Opportunity;
  writer: boolean;
  linked?: boolean;
  onChanged: () => void;
}) {
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);

  async function decide(status: Opportunity["status"]) {
    setBusy(true);
    setError(undefined);
    try {
      await apiFetch(`/opportunities/${item.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
    } catch (e) {
      setError((e as Error).message);
    }
    onChanged(); // also after a refusal: the report may have changed
    setBusy(false);
  }

  const details = [
    ["Expected benefit", item.expected_benefit],
    ["Who would do it", item.responsible],
    ["Resources needed", item.resources],
    ["Risks", item.risks],
    ["How to measure it", item.measurement],
  ];
  return (
    <article className="grid gap-2 rounded-lg border bg-card p-4 text-sm break-words">
      <h3 className="font-medium">{item.title}</h3>
      {linked && (
        <p className="text-muted-foreground">
          For{" "}
          <Link href={`/investigations/${item.investigation_id}`} className="text-primary underline">
            {item.pattern_title}
          </Link>
        </p>
      )}
      {item.stale && (
        <p className="text-destructive">
          The report behind this changed, so it is out of date.
        </p>
      )}
      <p>{item.action}</p>
      <dl className="grid gap-1">
        {details.map(([label, value]) => (
          <div key={label}>
            <dt className="inline font-medium">{label}: </dt>
            <dd className="inline">{value}</dd>
          </div>
        ))}
      </dl>
      <p className="text-muted-foreground">
        Rank score {Math.round(item.score)} of 100 · {item.people_affected} identified{" "}
        {item.people_affected === 1 ? "person" : "people"} affected · evidence{" "}
        {item.evidence_strength} · AI estimates: impact {item.impact}, complexity{" "}
        {item.complexity}, cost {item.cost}, time {item.time}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium capitalize">{item.status}</span>
        {writer &&
          !item.stale &&
          (item.status === "proposed" ? (
            <>
              <Button size="sm" disabled={busy} onClick={() => decide("accepted")}>
                Accept
              </Button>
              <Button size="sm" variant="outline" disabled={busy} onClick={() => decide("dismissed")}>
                Dismiss
              </Button>
            </>
          ) : (
            <Button size="sm" variant="outline" disabled={busy} onClick={() => decide("proposed")}>
              Reopen
            </Button>
          ))}
      </div>
      {error && <ErrorNotice message={error} />}
    </article>
  );
}
