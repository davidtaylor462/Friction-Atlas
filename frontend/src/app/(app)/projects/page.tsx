"use client";

import Link from "next/link";

import { SubmitForm } from "@/components/forms";
import { useMe } from "@/components/auth-gate";
import { Field } from "@/components/field";
import { Empty, ErrorNotice, Loading } from "@/components/states";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { apiFetch, type Project } from "@/lib/api";
import { useApi } from "@/lib/use-api";

export default function ProjectsPage() {
  const me = useMe();
  const { data, error, loading, reload } = useApi<Project[]>("/projects");

  return (
    <>
      <h1 className="text-2xl font-semibold">Projects</h1>
      {loading && <Loading />}
      {error && <ErrorNotice message={error} onRetry={reload} />}
      {data?.length === 0 && <Empty>No projects yet.</Empty>}
      {data && data.length > 0 && (
        <ul className="grid gap-3 sm:grid-cols-2">
          {data.map((project) => (
            <li key={project.id}>
              <Link
                href={`/projects/${project.id}`}
                className="block h-full rounded-lg border bg-card p-4 hover:border-primary"
              >
                <span className="font-medium break-words">{project.name}</span>
                {project.status === "archived" && (
                  <span className="ml-2 text-xs text-muted-foreground">Archived</span>
                )}
                <span className="mt-1 line-clamp-2 block text-sm text-muted-foreground">
                  {project.description || "No description"}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      {me.role !== "viewer" && (
        <Card className="max-w-lg">
          <CardHeader>
            <CardTitle>New project</CardTitle>
          </CardHeader>
          <CardContent>
            <SubmitForm
              action="Create project"
              onSubmit={async (values) => {
                await apiFetch("/projects", { method: "POST", body: JSON.stringify(values) });
                reload();
              }}
            >
              <Field label="Name" name="name" maxLength={200} />
              <div className="grid gap-1.5">
                <Label htmlFor="description">Description (optional)</Label>
                <Textarea id="description" name="description" maxLength={5000} />
              </div>
            </SubmitForm>
          </CardContent>
        </Card>
      )}
    </>
  );
}
