"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { useMe } from "@/components/auth-gate";
import { DeleteButton } from "@/components/delete-button";
import { ErrorNotice, Loading } from "@/components/states";
import { Button } from "@/components/ui/button";
import { apiFetch, type Project } from "@/lib/api";
import { useApi } from "@/lib/use-api";

export default function ProjectPage() {
  const { id } = useParams<{ id: string }>();
  const me = useMe();
  const router = useRouter();
  const { data: project, error, loading, reload } = useApi<Project>(
    `/projects/${encodeURIComponent(id)}`,
  );
  const [actionError, setActionError] = useState<string>();
  const [busy, setBusy] = useState(false);

  async function setStatus(status: Project["status"]) {
    setBusy(true);
    setActionError(undefined);
    try {
      await apiFetch(`/projects/${id}`, { method: "PATCH", body: JSON.stringify({ status }) });
      reload();
    } catch (e) {
      setActionError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Link href="/projects" className="text-sm text-primary underline">
        All projects
      </Link>
      {loading && <Loading />}
      {error && <ErrorNotice message={error} onRetry={reload} />}
      {project && (
        <>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <h1 className="text-2xl font-semibold break-words">{project.name}</h1>
              <p className="text-sm text-muted-foreground">
                {project.status === "active" ? "Active" : "Archived"} · created{" "}
                {new Date(project.created_at).toLocaleDateString()}
              </p>
            </div>
            {me.role !== "viewer" && (
              <Button
                variant="outline"
                disabled={busy}
                onClick={() => setStatus(project.status === "active" ? "archived" : "active")}
              >
                {project.status === "active" ? "Archive project" : "Restore project"}
              </Button>
            )}
          </div>
          {actionError && <ErrorNotice message={actionError} />}
          <p className="whitespace-pre-wrap break-words">
            {project.description || "No description."}
          </p>
          <Link
            href={`/projects/${project.id}/data`}
            className="block max-w-md rounded-lg border bg-card p-4 hover:border-primary"
          >
            <span className="font-medium">Data sources</span>
            <span className="block text-sm text-muted-foreground">
              Upload experiences and documents, or add one by hand.
            </span>
          </Link>
          <Link
            href={`/projects/${project.id}/friction`}
            className="block max-w-md rounded-lg border bg-card p-4 hover:border-primary"
          >
            <span className="font-medium">Friction patterns</span>
            <span className="block text-sm text-muted-foreground">
              Find problems that several people report, and see the evidence.
            </span>
          </Link>
          <Link
            href={`/projects/${project.id}/map`}
            className="block max-w-md rounded-lg border bg-card p-4 hover:border-primary"
          >
            <span className="font-medium">Friction map</span>
            <span className="block text-sm text-muted-foreground">
              See where in each service the problems are reported.
            </span>
          </Link>
          {me.role === "admin" && (
            <div className="justify-self-start">
              <DeleteButton
                path={`/projects/${project.id}`}
                what={`project ${project.name}`}
                label="Delete project"
                onDeleted={() => router.replace("/projects")}
              />
            </div>
          )}
        </>
      )}
    </>
  );
}
