"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { useMe } from "@/components/auth-gate";
import { ExportButtons } from "@/components/export-buttons";
import { ProposalPanel } from "@/components/proposal-panel";
import { Approval, ItemReview, type Send } from "@/components/review-controls";
import { Empty, ErrorNotice, Loading } from "@/components/states";
import { apiFetch } from "@/lib/api";
import {
  citationsFor,
  investigationStatus,
  verdictLabel,
  type Citation,
  type Investigation,
} from "@/lib/investigations";
import { latestFor } from "@/lib/review";
import { useApi } from "@/lib/use-api";

export default function InvestigationPage() {
  const { id } = useParams<{ id: string }>();
  const { data, error, loading, reload } = useApi<Investigation>(
    `/investigations/${encodeURIComponent(id)}`,
  );
  const me = useMe();
  const [sendError, setSendError] = useState<string>();
  const [busy, setBusy] = useState(false);
  const send: Send = async (path, body) => {
    setBusy(true);
    setSendError(undefined);
    let ok = true;
    try {
      await apiFetch(`/investigations/${encodeURIComponent(id)}/${path}`, {
        method: "POST",
        body: JSON.stringify(body),
      });
    } catch (e) {
      ok = false;
      setSendError((e as Error).message);
    }
    reload(); // also after a refusal: someone else may have changed it
    setBusy(false);
    return ok;
  };
  const active = !!data && !data.stale && ["queued", "running"].includes(data.status);
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(reload, 2000);
    return () => clearInterval(timer);
  }, [active, reload]);

  return (
    <>
      {loading && <Loading />}
      {error && <ErrorNotice message={error} onRetry={reload} />}
      {data && (
        <>
          <Link
            href={data.pattern_id ? `/patterns/${data.pattern_id}` : `/projects/${data.project_id}/friction`}
            className="text-sm text-primary underline"
          >
            {data.pattern_id ? "Back to the pattern" : "All friction patterns"}
          </Link>
          <h1 className="text-2xl font-semibold break-words">Investigation: {data.pattern_title}</h1>
          <p role="status" className="text-sm font-medium">
            {investigationStatus(data)}
            {active && data.stage && ` (${data.stage})`}
          </p>
          {!data.pattern_id && (
            <p className="text-sm text-muted-foreground">
              A later analysis replaced the pattern this was started from.
            </p>
          )}
          {data.status === "failed" && data.error && <ErrorNotice message={data.error} />}
          {data.warnings.map((warning) => (
            <p key={warning} className="text-sm text-destructive">
              {warning}
            </p>
          ))}
          {data.report && (
            <Report
              data={data}
              report={data.report}
              writer={me.role !== "viewer" && data.status === "completed"}
              busy={busy}
              send={send}
              error={sendError}
            />
          )}
        </>
      )}
    </>
  );
}

function Report({
  data,
  report,
  writer,
  busy,
  send,
  error,
}: {
  data: Investigation;
  report: NonNullable<Investigation["report"]>;
  writer: boolean;
  busy: boolean;
  send: Send;
  error: string | undefined;
}) {
  const { sample, verification } = report;
  const keys = [report.problem, ...report.findings, ...report.hypotheses].map((item) => item.key);
  const review = (item: { key: string; statement: string }) => (
    <ItemReview
      itemKey={item.key}
      statement={item.statement}
      review={latestFor(data.reviews, item.key)}
      backed={data.citations.some(
        (c) => c.item_key === item.key && c.stance === "supports" && c.valid,
      )}
      writer={writer}
      busy={busy}
      send={send}
    />
  );
  return (
    <>
      <p className="rounded-lg border border-dashed p-3 text-sm">
        {data.review_status === "approved"
          ? "Written and checked by AI, then approved by a person."
          : data.review_status
            ? "Written and checked by AI. A person's review is shown under each item."
            : "Written and checked by AI. No person has reviewed it."}{" "}
        Nothing here is a proven cause.
      </p>
      <Section title="Problem">
        <p className="break-words">{report.problem.statement}</p>
        <p className="text-xs font-medium">{verdictLabel(report.problem.verdict)}</p>
        <p className="text-xs text-muted-foreground">{report.problem.note}</p>
        <Evidence data={data} items={citationsFor(data.citations, "p", "supports")} />
        {review(report.problem)}
      </Section>

      <Section title="Findings">
        {report.findings.length === 0 && <Empty>No findings.</Empty>}
        {report.findings.map((finding) => (
          <Claim key={finding.key} label={finding.kind} statement={finding.statement}>
            <p className="text-xs font-medium">{verdictLabel(finding.verdict)}</p>
            <p className="text-xs text-muted-foreground">{finding.note}</p>
            <Evidence data={data} items={citationsFor(data.citations, finding.key, "supports")} />
            {review(finding)}
          </Claim>
        ))}
      </Section>

      <Section title="Possible causes (hypotheses)">
        {report.hypotheses.map((hypothesis) => (
          <Claim key={hypothesis.key} label="hypothesis" statement={hypothesis.statement}>
            <p className="text-xs font-medium">
              {verdictLabel(hypothesis.verdict)} · Confidence: {hypothesis.confidence}
            </p>
            <p className="text-xs text-muted-foreground">{hypothesis.note}</p>
            <ul className="list-disc pl-5 text-xs text-muted-foreground">
              {hypothesis.confidence_reasons.map((reason) => (
                <li key={reason}>{reason}</li>
              ))}
            </ul>
            <h4 className="text-sm font-medium">Supporting evidence</h4>
            <Evidence data={data} items={citationsFor(data.citations, hypothesis.key, "supports")} />
            <h4 className="text-sm font-medium">Contradicting evidence</h4>
            <Evidence data={data} items={citationsFor(data.citations, hypothesis.key, "contradicts")} />
            {hypothesis.missing_evidence.length > 0 && (
              <>
                <h4 className="text-sm font-medium">Missing evidence</h4>
                <List items={hypothesis.missing_evidence} />
              </>
            )}
            {review(hypothesis)}
          </Claim>
        ))}
      </Section>

      <Section title="Unknown">
        {report.unknowns.length ? <List items={report.unknowns} /> : <Empty>None listed.</Empty>}
      </Section>
      <Section title="Questions to investigate next">
        {report.questions.length ? <List items={report.questions} /> : <Empty>None listed.</Empty>}
      </Section>

      <Section title="Verification">
        <p className="text-sm">
          A second AI call, without the investigator&apos;s reasoning, decided:{" "}
          <strong>{verification.decision}</strong>.
        </p>
        <ul className="list-disc pl-5 text-sm">
          <li>
            Contrary evidence {verification.contradictions_ignored ? "was passed over" : "was not found to be passed over"}.
            {verification.contradiction_note && ` ${verification.contradiction_note}`}
          </li>
          <li>
            Different explanations{" "}
            {verification.alternatives_considered ? "were considered" : "were not properly considered"}.
          </li>
          <li>{verification.sample_note}</li>
          <li>
            {sample.reports} reports in this pattern, from {sample.independent_people} identified
            people ({sample.without_id} without an ID), of {sample.reports_in_project} in the
            project. {sample.note}
          </li>
        </ul>
        <p className="text-xs text-muted-foreground">
          Tokens used: {data.input_tokens.toLocaleString()} in, {data.output_tokens.toLocaleString()}{" "}
          out.
        </p>
      </Section>

      {data.review_status === "approved" && !data.evidence_lost && (
        <Section title="Proposed improvements">
          <ProposalPanel investigationId={data.id} writer={writer} />
        </Section>
      )}

      <Section title="Approval and report">
        {data.evidence_lost && (
          <p className="text-sm text-destructive">
            Something the AI read has been deleted, so this can no longer be approved or exported.
          </p>
        )}
        {data.review_status === "approved" && !data.evidence_lost && (
          <>
            <p className="text-sm">Report version {data.report_version} is ready.</p>
            <ExportButtons investigationId={data.id} />
          </>
        )}
        {writer ? (
          <Approval
            keys={keys}
            reviews={data.reviews}
            outcome={data.outcome}
            revision={data.revision}
            evidenceLost={data.evidence_lost}
            busy={busy}
            send={send}
          />
        ) : (
          data.review_status !== "approved" && (
            <p className="text-sm text-muted-foreground">Not yet approved.</p>
          )
        )}
        {error && <ErrorNotice message={error} />}
      </Section>
    </>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="grid gap-2">
      <h2 className="text-lg font-semibold">{title}</h2>
      {children}
    </section>
  );
}

function Claim({
  label,
  statement,
  children,
}: {
  label: string;
  statement: string;
  children: React.ReactNode;
}) {
  return (
    <article className="grid gap-2 rounded-lg border bg-card p-4">
      <h3 className="text-sm break-words">
        <span className="mr-2 rounded-full border px-2 py-0.5 text-xs font-medium capitalize">
          {label}
        </span>
        {statement}
      </h3>
      {children}
    </article>
  );
}

function Evidence({ data, items }: { data: Investigation; items: Citation[] }) {
  if (!items.length) return <p className="text-xs text-muted-foreground">None cited.</p>;
  return (
    <ul className="grid gap-2">
      {items.map((item, index) => (
        <li key={index} className="border-l-2 pl-3 text-sm">
          {item.quote && <blockquote className="break-words">“{item.quote}”</blockquote>}
          {!item.valid && <p className="text-xs text-destructive">Not counted: {item.problem}</p>}
          {item.source_id && (
            <details className="text-xs text-muted-foreground">
              <summary>
                <Link href={`/projects/${data.project_id}/data/${item.source_id}`} className="underline">
                  {item.source_name}
                </Link>
                , {item.location} · {item.source_kind === "document" ? "document" : "report"}
              </summary>
              <p className="whitespace-pre-wrap break-words">{item.text}</p>
            </details>
          )}
        </li>
      ))}
    </ul>
  );
}

function List({ items }: { items: string[] }) {
  return (
    <ul className="list-disc pl-5 text-sm">
      {items.map((item, index) => (
        <li key={index} className="break-words">
          {item}
        </li>
      ))}
    </ul>
  );
}
