"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { useMe } from "@/components/auth-gate";
import { SourceStatus } from "@/components/source-status";
import { Empty, ErrorNotice, Loading } from "@/components/states";
import { Button } from "@/components/ui/button";
import { apiFetch, type Records, type Source } from "@/lib/api";
import { useApi } from "@/lib/use-api";

const PAGE = 50;

export default function SourcePage() {
  const { id, sourceId } = useParams<{ id: string; sourceId: string }>();
  const [offset, setOffset] = useState(0);
  const path = `/sources/${encodeURIComponent(sourceId)}`;
  const source = useApi<Source>(path);
  const records = useApi<Records>(`${path}/records?offset=${offset}&limit=${PAGE}`);

  const status = source.data?.processing_status;
  const reloadSource = source.reload;
  const reloadRecords = records.reload;
  useEffect(() => {
    if (status !== "queued" && status !== "processing") return;
    const timer = setInterval(() => {
      reloadSource();
      reloadRecords();
    }, 2000);
    return () => clearInterval(timer);
  }, [status, reloadSource, reloadRecords]);

  const data = source.data;
  const removed = Object.entries(data?.redactions ?? {});

  return (
    <>
      <Link href={`/projects/${id}/data`} className="text-sm text-primary underline">
        Data sources
      </Link>
      {source.loading && <Loading />}
      {source.error && <ErrorNotice message={source.error} onRetry={reloadSource} />}
      {data && (
        <>
          <h1 className="text-2xl font-semibold break-all">{data.source_name}</h1>
          <SourceStatus source={data} />
          <ul className="grid gap-1 text-sm text-muted-foreground">
            {removed.length > 0 && (
              <li>Removed: {removed.map(([k, n]) => `${n} ${k.toLowerCase()}`).join(", ")}</li>
            )}
            {data.skipped_count > 0 && <li>{data.skipped_count} row(s) had no text.</li>}
            {data.ignored_columns.length > 0 && (
              <li>Columns discarded: {data.ignored_columns.join(", ")}</li>
            )}
            {data.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </>
      )}
      {records.error && <ErrorNotice message={records.error} onRetry={reloadRecords} />}
      {records.data?.total === 0 && <Empty>No records.</Empty>}
      {records.data && records.data.total > 0 && (
        <>
          <ul className="divide-y rounded-lg border bg-card">
            {records.data.items.map((record) => (
              <RecordRow key={record.id} record={record} />
            ))}
          </ul>
          {records.data.total > PAGE && (
            <div className="flex items-center gap-3 text-sm">
              <Button variant="outline" disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>
                Previous
              </Button>
              <span>
                {offset + 1}–{Math.min(offset + PAGE, records.data.total)} of {records.data.total}
              </span>
              <Button
                variant="outline"
                disabled={offset + PAGE >= records.data.total}
                onClick={() => setOffset(offset + PAGE)}
              >
                Next
              </Button>
            </div>
          )}
        </>
      )}
    </>
  );
}

function RecordRow({ record }: { record: Records["items"][number] }) {
  const me = useMe();
  const [original, setOriginal] = useState<string>();
  const [error, setError] = useState<string>();

  async function toggle() {
    if (original !== undefined) return setOriginal(undefined);
    setError(undefined);
    try {
      setOriginal((await apiFetch<{ text: string }>(`/records/${record.id}/original`)).text);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <li className="grid gap-2 p-4">
      <p className="text-xs text-muted-foreground">
        {[record.location, record.service, record.reference, record.occurred_on]
          .filter(Boolean)
          .join(" · ")}
      </p>
      <p className="text-sm break-words whitespace-pre-wrap">{record.text}</p>
      {original !== undefined && (
        <div className="rounded-md border border-brand-accent bg-background p-3">
          <p className="text-xs font-medium">Unredacted original · this view was logged</p>
          <p className="text-sm break-words whitespace-pre-wrap">{original}</p>
        </div>
      )}
      {error && <ErrorNotice message={error} />}
      {me.role === "admin" && (
        <button type="button" onClick={toggle} className="justify-self-start text-xs underline">
          {original === undefined ? "Show original" : "Hide original"}
        </button>
      )}
    </li>
  );
}
