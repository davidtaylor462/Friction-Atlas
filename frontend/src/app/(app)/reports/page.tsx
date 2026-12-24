"use client";

import Link from "next/link";

import { ExportButtons } from "@/components/export-buttons";
import { Empty, ErrorNotice, Loading } from "@/components/states";
import { useApi } from "@/lib/use-api";

type Report = {
  investigation_id: string;
  project_name: string;
  pattern_title: string;
  version: number;
  approved_by: string | null;
  approved_at: string;
  stale: boolean;
};

export default function ReportsPage() {
  const { data, error, loading, reload } = useApi<Report[]>("/reports");

  return (
    <>
      <h1 className="text-2xl font-semibold">Reports</h1>
      {loading && <Loading />}
      {error && <ErrorNotice message={error} onRetry={reload} />}
      {data && data.length === 0 && (
        <Empty>No reports yet. A report appears once a person approves an investigation.</Empty>
      )}
      {data && data.length > 0 && (
        <ul className="grid gap-3">
          {data.map((report) => (
            <li key={report.investigation_id} className="grid gap-2 rounded-lg border bg-card p-4">
              <Link
                href={`/investigations/${report.investigation_id}`}
                className="font-medium break-words text-primary underline"
              >
                {report.pattern_title}
              </Link>
              <p className="text-sm text-muted-foreground">
                {report.project_name} · version {report.version} · approved by{" "}
                {report.approved_by ?? "a former member"} on{" "}
                {new Date(report.approved_at).toLocaleDateString()}
              </p>
              {report.stale ? (
                <p className="text-sm text-destructive">
                  Something the AI read has been deleted. Investigate again to report on this.
                </p>
              ) : (
                <ExportButtons investigationId={report.investigation_id} />
              )}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
