"use client";

import Link from "next/link";
import { useParams } from "next/navigation";

import { InvestigationPanel } from "@/components/investigation-panel";
import { PatternBadges } from "@/components/pattern-badges";
import { ErrorNotice, Loading } from "@/components/states";
import { scoreRows, submitters, type PatternDetail } from "@/lib/patterns";
import { useApi } from "@/lib/use-api";

export default function PatternPage() {
  const { id } = useParams<{ id: string }>();
  const { data, error, loading, reload } = useApi<PatternDetail>(
    `/patterns/${encodeURIComponent(id)}`,
  );

  return (
    <>
      {loading && <Loading />}
      {error && <ErrorNotice message={error} onRetry={reload} />}
      {data && (
        <>
          <Link href={`/projects/${data.project_id}/friction`} className="text-sm text-primary underline">
            All friction patterns
          </Link>
          <h1 className="text-2xl font-semibold break-words">{data.title}</h1>
          <PatternBadges pattern={data} />
          <p className="break-words">{data.description}</p>
          <p className="text-sm text-muted-foreground">
            Written by AI from the experiences below. It describes what people reported, not a
            verified cause.
          </p>

          <section className="grid gap-2">
            <h2 className="text-lg font-semibold">Scores</h2>
            <dl className="grid gap-x-6 gap-y-1 rounded-lg border bg-card p-4 text-sm sm:grid-cols-2">
              <Row label="Reports" value={`${data.frequency} from ${submitters(data)}`} />
              <Row label="Average severity (AI-rated)" value={`${data.severity} of 5`} />
              {scoreRows(data.scores).map((row) => (
                <Row key={row.label} {...row} />
              ))}
              <Row label="Priority" value={`${Math.round(data.priority * 100)} / 100`} />
              <Row label="Services" value={data.services.join(", ") || "Not stated"} />
              <Row
                label="Journey stages (AI-rated)"
                value={data.journey_stages.map((s) => s.replaceAll("_", " ")).join(", ")}
              />
            </dl>
            <p className="text-xs text-muted-foreground">
              AI-rated values are the model&apos;s judgment of the text, not measurements. Services
              and reach use only the service names in your data.
            </p>
          </section>

          <section className="grid gap-2">
            <h2 className="text-lg font-semibold">How much to trust this</h2>
            <ul className="list-disc pl-5 text-sm">
              {data.confidence_reasons.map((reason) => (
                <li key={reason}>{reason}</li>
              ))}
            </ul>
          </section>

          <section className="grid gap-2">
            <h2 className="text-lg font-semibold">Related patterns</h2>
            {data.related.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                No other pattern shares its people, service or wording.
              </p>
            ) : (
              <ul className="divide-y rounded-lg border bg-card">
                {data.related.map((other) => (
                  <li key={other.id} className="px-4 py-3 text-sm break-words">
                    <Link href={`/patterns/${other.id}`} className="font-medium text-primary underline">
                      {other.title}
                    </Link>
                    <span className="block text-muted-foreground">{other.reasons.join(" ")}</span>
                  </li>
                ))}
              </ul>
            )}
            <p className="text-xs text-muted-foreground">
              Related does not mean that one causes the other.
            </p>
          </section>

          <InvestigationPanel
            patternId={data.id}
            projectId={data.project_id}
            investigations={data.investigations}
          />

          <section className="grid gap-2">
            <h2 className="text-lg font-semibold">Supporting experiences</h2>
            <ul className="divide-y rounded-lg border bg-card">
              {data.experiences.map((item) => (
                <li key={item.id} className="grid gap-1 p-4 text-sm">
                  <p className="whitespace-pre-wrap break-words">{item.text}</p>
                  <p className="text-xs break-words text-muted-foreground">
                    <Link href={`/projects/${data.project_id}/data/${item.source_id}`} className="underline">
                      {item.source_name}
                    </Link>
                    , {item.location}
                    {item.service && ` · ${item.service}`}
                    {item.occurred_on && ` · ${item.occurred_on}`}
                    {!item.has_submitter && " · no submitter ID"}
                    {item.kind === "duplicate" && " · resubmission, not counted"}
                  </p>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="text-right tabular-nums">{value}</dd>
    </div>
  );
}
