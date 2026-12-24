"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { useMe } from "@/components/auth-gate";
import { PatternBadges } from "@/components/pattern-badges";
import { Empty, ErrorNotice, Loading } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { investigationStatus, type InvestigationSummary } from "@/lib/investigations";
import { apiFetch, type Project } from "@/lib/api";
import { requestEstimate, submitters, type AnalysisState, type Pattern } from "@/lib/patterns";
import { useApi } from "@/lib/use-api";

export default function FrictionPage() {
  const { id } = useParams<{ id: string }>();
  const base = `/projects/${encodeURIComponent(id)}`;
  const me = useMe();
  const project = useApi<Project>(base);
  const analysis = useApi<AnalysisState>(`${base}/analysis`);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const query = new URLSearchParams({ q: search, ...(status && { status }) });
  const patterns = useApi<Pattern[]>(`${base}/patterns?${query}`);

  const investigations = useApi<InvestigationSummary[]>(`${base}/investigations`);
  const run = analysis.data?.run;
  const active = !!run && !run.stale && ["queued", "running"].includes(run.status);
  const reloadAnalysis = analysis.reload;
  const reloadPatterns = patterns.reload;
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(reloadAnalysis, 2000);
    return () => clearInterval(timer);
  }, [active, reloadAnalysis]);
  // A finished run has new patterns.
  useEffect(() => {
    if (run?.status === "completed") reloadPatterns();
  }, [run?.status, run?.updated_at, reloadPatterns]);

  const writer = me.role !== "viewer" && project.data?.status === "active";

  return (
    <>
      <Link href={`/projects/${id}`} className="text-sm text-primary underline">
        {project.data?.name ?? "Project"}
      </Link>
      <h1 className="text-2xl font-semibold">Friction patterns</h1>
      {analysis.loading && <Loading />}
      {analysis.error && <ErrorNotice message={analysis.error} onRetry={reloadAnalysis} />}
      {analysis.data && (
        <AnalysisCard projectId={id} state={analysis.data} writer={writer} onStarted={reloadAnalysis} />
      )}

      <div className="flex flex-wrap items-end gap-3">
        <div className="grid flex-1 gap-1.5">
          <Label htmlFor="search">Search patterns</Label>
          <Input id="search" value={search} maxLength={200} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="status">Status</Label>
          <select
            id="status"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            className="h-9 rounded-lg border border-input bg-card px-2"
          >
            <option value="">All</option>
            <option value="recurring">Recurring</option>
            <option value="independence_unknown">Independence unknown</option>
            <option value="emerging">Isolated or emerging</option>
          </select>
        </div>
      </div>
      {patterns.error && <ErrorNotice message={patterns.error} onRetry={reloadPatterns} />}
      {patterns.data?.length === 0 && (
        <Empty>
          {search || status
            ? "No pattern matches."
            : run?.status === "completed"
              ? "No group of similar experiences was found. That can mean the reports are isolated, or that there are too few."
              : "No patterns yet. Run an analysis to look for recurring problems."}
        </Empty>
      )}
      <ul className="grid gap-3">
        {patterns.data?.map((pattern) => (
          <li key={pattern.id} className="grid gap-2 rounded-lg border bg-card p-4">
            <Link href={`/patterns/${pattern.id}`} className="font-medium break-words text-primary underline">
              {pattern.title}
            </Link>
            <PatternBadges pattern={pattern} />
            <p className="text-sm break-words">{pattern.description}</p>
            <p className="text-xs break-words text-muted-foreground">
              {pattern.frequency} reports from {submitters(pattern)}
              {pattern.services.length > 0 && ` · ${pattern.services.join(", ")}`}
            </p>
          </li>
        ))}
      </ul>
      {/* Listed here too, so one is not lost when a new analysis replaces its pattern. */}
      {!!investigations.data?.length && (
        <section className="grid gap-2">
          <h2 className="text-lg font-semibold">Investigations</h2>
          <ul className="grid gap-1">
            {investigations.data.map((i) => (
              <li key={i.id}>
                <Link href={`/investigations/${i.id}`} className="text-sm break-words text-primary underline">
                  {i.pattern_title} · {investigationStatus(i)}
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

function AnalysisCard({
  projectId,
  state,
  writer,
  onStarted,
}: {
  projectId: string;
  state: AnalysisState;
  writer: boolean;
  onStarted: () => void;
}) {
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);
  const { run, record_count: records, analyzed_count: analyzed } = state;
  const active = !!run && !run.stale && ["queued", "running"].includes(run.status);

  async function start() {
    setBusy(true);
    setError(undefined);
    try {
      await apiFetch(`/projects/${projectId}/analysis`, { method: "POST" });
      onStarted();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Analysis</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3 text-sm">
        <p>
          {records} experiences, {records - analyzed} not yet analyzed.
        </p>
        {active && (
          <p role="status">
            {run.status === "queued"
              ? "Waiting for the analysis worker…"
              : run.stage === "grouping"
                ? `Grouping similar experiences: ${run.processed} of ${run.total} groups checked`
                : `Reading experiences: ${run.processed} of ${run.total}`}
          </p>
        )}
        {run?.stale && <ErrorNotice message="The last analysis stopped responding. Run it again." />}
        {run?.status === "failed" && run.error && <ErrorNotice message={run.error} />}
        {run?.status === "completed" && (
          <>
            <p>
              Last analysis finished {new Date(run.updated_at).toLocaleString()}:{" "}
              {run.pattern_count} patterns.
              {run.skipped_count > 0 &&
                ` ${run.skipped_count} experiences could not be read and are not included.`}
              {records < 2 && " At least two experiences are needed to find a pattern."}
            </p>
            {run.warnings.map((warning) => (
              <p key={warning} className="text-destructive">
                {warning}
              </p>
            ))}
            <p className="text-xs text-muted-foreground">
              Tokens used: {run.input_tokens.toLocaleString()} in,{" "}
              {run.output_tokens.toLocaleString()} out.
            </p>
          </>
        )}
        {!state.configured && (
          <p className="rounded-lg border border-dashed p-3">
            <strong>Setup needed: AI analysis is not configured.</strong> An administrator of this
            installation must put ANTHROPIC_API_KEY in backend/.env, or run{" "}
            <code>ant auth login</code>, then restart the API and the worker.
          </p>
        )}
        {writer && state.configured && records > 0 && (
          <>
            <p className="text-muted-foreground">
              The redacted text of new experiences, and short AI summaries and service names of
              earlier ones, are sent to Anthropic&apos;s Claude API, which keeps them for 30 days.
              Redaction can miss things. {requestEstimate(records - analyzed)}
            </p>
            <Button className="justify-self-start" disabled={busy || active} onClick={start}>
              Run analysis
            </Button>
          </>
        )}
        {records === 0 && (
          <p>
            <Link href={`/projects/${projectId}/data`} className="text-primary underline">
              Add experiences
            </Link>{" "}
            first.
          </p>
        )}
        {error && <ErrorNotice message={error} />}
      </CardContent>
    </Card>
  );
}
