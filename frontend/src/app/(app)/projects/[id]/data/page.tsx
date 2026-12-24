"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { useMe } from "@/components/auth-gate";
import { DeleteButton } from "@/components/delete-button";
import { Field } from "@/components/field";
import { SubmitForm } from "@/components/forms";
import { SourceStatus } from "@/components/source-status";
import { Empty, ErrorNotice, Loading } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { apiFetch, type Project, type Source } from "@/lib/api";
import { useApi } from "@/lib/use-api";

export default function DataPage() {
  const { id } = useParams<{ id: string }>();
  const me = useMe();
  const project = useApi<Project>(`/projects/${encodeURIComponent(id)}`);
  const sources = useApi<Source[]>(`/projects/${encodeURIComponent(id)}/sources`);
  const [retryError, setRetryError] = useState<string>();

  const pending = sources.data?.some((s) => !s.stale && ["queued", "processing"].includes(s.processing_status));
  const { reload } = sources;
  useEffect(() => {
    if (!pending) return;
    const timer = setInterval(reload, 2000);
    return () => clearInterval(timer);
  }, [pending, reload]);

  async function retry(sourceId: string) {
    setRetryError(undefined);
    try {
      await apiFetch(`/sources/${sourceId}/retry`, { method: "POST" });
    } catch (e) {
      setRetryError((e as Error).message);
    }
    reload();
  }

  const writer = me.role !== "viewer" && project.data?.status === "active";

  return (
    <>
      <Link href={`/projects/${id}`} className="text-sm text-primary underline">
        {project.data?.name ?? "Project"}
      </Link>
      <h1 className="text-2xl font-semibold">Data sources</h1>
      {sources.loading && <Loading />}
      {sources.error && <ErrorNotice message={sources.error} onRetry={reload} />}
      {retryError && <ErrorNotice message={retryError} />}
      {sources.data?.length === 0 && <Empty>No data yet.</Empty>}
      {sources.data && sources.data.length > 0 && (
        <ul className="divide-y rounded-lg border bg-card">
          {sources.data.map((source) => (
            <li key={source.id} className="flex flex-wrap items-center justify-between gap-3 p-4">
              <div className="min-w-0">
                <Link
                  href={`/projects/${id}/data/${source.id}`}
                  className="font-medium break-all text-primary underline"
                >
                  {source.source_name}
                </Link>
                <p className="text-xs text-muted-foreground">
                  {source.kind === "document" ? "Document" : "Experiences"} ·{" "}
                  {new Date(source.created_at).toLocaleString()}
                </p>
              </div>
              <div className="flex items-center gap-3">
                <SourceStatus source={source} />
                {writer &&
                  source.source_type !== "manual" &&
                  (source.stale || ["failed", "queued"].includes(source.processing_status)) && (
                    <Button variant="outline" size="sm" onClick={() => retry(source.id)}>
                      Retry
                    </Button>
                  )}
                {me.role === "admin" && (
                  <DeleteButton
                    path={`/sources/${source.id}`}
                    what={source.source_name}
                    onDeleted={reload}
                  />
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      {project.data?.status === "archived" && (
        <Empty>This project is archived. Restore it to add data.</Empty>
      )}
      {writer && (
        <div className="grid items-start gap-4 lg:grid-cols-2">
          <UploadCard projectId={id} onDone={reload} />
          <ManualCard projectId={id} onDone={reload} />
        </div>
      )}
    </>
  );
}

function Attestation() {
  return (
    <label className="flex items-start gap-2 text-sm">
      <input type="checkbox" name="attested" value="true" required className="mt-1" />
      <span>I confirm we are authorized to use this data for this purpose.</span>
    </label>
  );
}

function UploadCard({ projectId, onDone }: { projectId: string; onDone: () => void }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Upload a file</CardTitle>
      </CardHeader>
      <CardContent>
        <SubmitForm
          action="Upload"
          onSubmit={async (_values, body) => {
            await apiFetch(`/projects/${projectId}/sources`, { method: "POST", body });
            onDone();
          }}
        >
          <div className="grid gap-1.5">
            <Label htmlFor="kind">This file contains</Label>
            <select id="kind" name="kind" className="h-9 rounded-lg border border-input bg-card px-2">
              <option value="experiences">People&apos;s experiences (CSV or TXT)</option>
              <option value="document">An institutional document (PDF, DOCX or TXT)</option>
            </select>
          </div>
          <Field label="File (up to 10 MB)" name="file" type="file" accept=".csv,.txt,.pdf,.docx" />
          <Field
            label="CSV text column (only if it is not named 'text' or similar)"
            name="text_column"
            required={false}
          />
          <p className="text-xs text-muted-foreground">
            Names, contact details and ID numbers are removed automatically. This can miss things,
            so remove what you can before uploading. CSV columns that are not used are discarded.
          </p>
          <Attestation />
        </SubmitForm>
      </CardContent>
    </Card>
  );
}

function ManualCard({ projectId, onDone }: { projectId: string; onDone: () => void }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Add one experience</CardTitle>
      </CardHeader>
      <CardContent>
        <SubmitForm
          action="Add experience"
          onSubmit={async (values) => {
            await apiFetch(`/projects/${projectId}/experiences`, {
              method: "POST",
              body: JSON.stringify({
                ...values,
                occurred_on: values.occurred_on || null,
                attested: values.attested === "true",
              }),
            });
            onDone();
          }}
        >
          <div className="grid gap-1.5">
            <Label htmlFor="text">What happened</Label>
            <Textarea id="text" name="text" required maxLength={20000} />
          </div>
          <Field label="Service (optional)" name="service" required={false} maxLength={200} />
          <Field
            label="Person's ID or case number (optional, stored only as a hash)"
            name="submitter_ref"
            required={false}
            maxLength={200}
          />
          <Field label="Date (optional)" name="occurred_on" type="date" required={false} />
          <Attestation />
        </SubmitForm>
      </CardContent>
    </Card>
  );
}
