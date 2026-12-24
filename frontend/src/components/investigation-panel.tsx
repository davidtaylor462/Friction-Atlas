"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { useMe } from "@/components/auth-gate";
import { ErrorNotice } from "@/components/states";
import { Button } from "@/components/ui/button";
import { apiFetch, type Project } from "@/lib/api";
import { investigationStatus, type InvestigationSummary } from "@/lib/investigations";
import { useApi } from "@/lib/use-api";

export function InvestigationPanel({
  patternId,
  projectId,
  investigations,
}: {
  patternId: string;
  projectId: string;
  investigations: InvestigationSummary[];
}) {
  const me = useMe();
  const router = useRouter();
  const project = useApi<Project>(`/projects/${projectId}`);
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);
  const writer = me.role !== "viewer" && project.data?.status === "active";

  async function start() {
    setBusy(true);
    setError(undefined);
    try {
      const started = await apiFetch<InvestigationSummary>(`/patterns/${patternId}/investigations`, {
        method: "POST",
      });
      router.push(`/investigations/${started.id}`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <section className="grid gap-2">
      <h2 className="text-lg font-semibold">Investigations</h2>
      {investigations.length === 0 && (
        <p className="text-sm text-muted-foreground">No cause has been investigated yet.</p>
      )}
      <ul className="grid gap-1">
        {investigations.map((i) => (
          <li key={i.id}>
            <Link href={`/investigations/${i.id}`} className="text-sm text-primary underline">
              {new Date(i.created_at).toLocaleString()} · {investigationStatus(i)}
            </Link>
          </li>
        ))}
      </ul>
      {writer && (
        <>
          <p className="text-sm text-muted-foreground">
            The redacted text of this pattern&apos;s reports, and of any report or document passage
            the search finds, is sent to Anthropic&apos;s Claude API, which keeps it for 30 days.
            One investigation makes several requests.
          </p>
          <Button className="justify-self-start" disabled={busy} onClick={start}>
            Investigate causes
          </Button>
        </>
      )}
      {error && <ErrorNotice message={error} />}
    </section>
  );
}
