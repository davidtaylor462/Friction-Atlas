"use client";

import { useState } from "react";

import { useMe } from "@/components/auth-gate";
import { Field } from "@/components/field";
import { SubmitForm } from "@/components/forms";
import { ErrorNotice, Loading } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { apiFetch, type Project } from "@/lib/api";
import { retentionDays, type ProjectSettings, type Role, type Settings } from "@/lib/governance";
import { useApi } from "@/lib/use-api";

const ROLES: Role[] = ["admin", "analyst", "viewer"];
const SELECT = "h-9 rounded-lg border border-input bg-card px-2";
// Equity is never assessed, so it has no weight to set.
const WEIGHTS = ["frequency", "severity", "reach", "persistence", "actionability"];

export default function SettingsPage() {
  const me = useMe();
  const { data, error, loading, reload } = useApi<Settings>("/settings");
  const admin = me.role === "admin";

  return (
    <>
      <h1 className="text-2xl font-semibold">Settings</h1>
      {loading && <Loading />}
      {error && <ErrorNotice message={error} onRetry={reload} />}
      {data && (
        <>
          <Organization data={data} admin={admin} reload={reload} />
          <Members data={data} admin={admin} myId={me.id} reload={reload} />
          <Scoring writer={me.role !== "viewer"} />
          <Card>
            <CardHeader>
              <CardTitle>AI</CardTitle>
            </CardHeader>
            <CardContent className="text-sm">
              <p>
                {data.ai.configured
                  ? `Configured, using ${data.ai.model}.`
                  : "Not configured. Analysis, investigation and proposals are unavailable until the server has a Claude credential."}
              </p>
              <p className="text-muted-foreground">
                The credential and model are set on the server, not here.
              </p>
            </CardContent>
          </Card>
        </>
      )}
    </>
  );
}

function Organization({ data, admin, reload }: { data: Settings; admin: boolean; reload: () => void }) {
  const { name, industry, retention_days } = data.organization;
  const [pending, setPending] = useState<{ values: Record<string, string>; sources: number }>();
  const [saved, setSaved] = useState(false);

  async function save(values: Record<string, string>, confirm?: number) {
    setSaved(false);
    const days = retentionDays(values.retention_days);
    // Shortening retention deletes data, so say how much and ask before saving.
    if (days && confirm === undefined) {
      const { sources } = await apiFetch<{ sources: number }>(`/settings/retention?days=${days}`);
      if (sources) return setPending({ values, sources });
    }
    await apiFetch("/settings", {
      method: "PATCH",
      body: JSON.stringify({
        name: values.name,
        industry: values.industry,
        retention_days: days,
        confirm_deletion: confirm ?? null,
      }),
    });
    setPending(undefined);
    setSaved(true);
    reload();
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Organization</CardTitle>
      </CardHeader>
      <CardContent>
        {admin ? (
          <SubmitForm
            key={`${name}-${industry}-${retention_days}`}
            action="Save"
            onSubmit={(values) => save(values)}
          >
            <Field label="Name" name="name" defaultValue={name} maxLength={200} />
            <Field label="Industry" name="industry" defaultValue={industry} maxLength={200} />
            <Field
              label="Delete uploaded data after this many days (blank keeps it)"
              name="retention_days"
              type="number"
              min={1}
              max={36500}
              required={false}
              defaultValue={retention_days ?? ""}
              onChange={() => setPending(undefined)}
            />
            <p className="text-xs text-muted-foreground">
              Counted from the upload date. Patterns, investigations and reports made from deleted
              data are deleted with it.
            </p>
          </SubmitForm>
        ) : (
          <p className="text-sm">
            {name} · {industry} ·{" "}
            {retention_days ? `data kept for ${retention_days} days` : "data kept until deleted"}
          </p>
        )}
        {saved && (
          <p role="status" className="mt-3 text-sm">
            Organization saved.
          </p>
        )}
        {pending && (
          <div role="alert" className="mt-3 grid justify-items-start gap-2 text-sm">
            <p>
              Not saved yet. Keeping data for {pending.values.retention_days} days would permanently
              delete {pending.sources}{" "}
              {pending.sources === 1 ? "data source" : "data sources"} and everything made from{" "}
              {pending.sources === 1 ? "it" : "them"}.
            </p>
            <SubmitForm action="Save and delete" onSubmit={() => save(pending.values, pending.sources)}>
              <span />
            </SubmitForm>
            <Button variant="outline" size="sm" onClick={() => setPending(undefined)}>
              Cancel
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function Members({
  data,
  admin,
  myId,
  reload,
}: {
  data: Settings;
  admin: boolean;
  myId: string;
  reload: () => void;
}) {
  const [error, setError] = useState<string>();
  const [removing, setRemoving] = useState<string>();

  async function change(path: string, init: RequestInit, mine = false) {
    setError(undefined);
    try {
      await apiFetch(path, init);
      // A change to yourself changes what every screen may show.
      if (mine) return window.location.reload();
    } catch (e) {
      setError((e as Error).message);
    }
    setRemoving(undefined);
    reload();
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Members</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4">
        <ul className="divide-y">
          {data.members.map((member) => (
            <li key={member.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
              <span className="min-w-0 break-words">
                {member.name} <span className="text-muted-foreground">{member.email}</span>
              </span>
              {admin ? (
                <span className="flex items-center gap-2">
                  <select
                    aria-label={`Role of ${member.name}`}
                    value={member.role}
                    onChange={(e) =>
                      change(
                        `/members/${member.id}`,
                        { method: "PATCH", body: JSON.stringify({ role: e.target.value }) },
                        member.id === myId,
                      )
                    }
                    className={SELECT}
                  >
                    {ROLES.map((role) => (
                      <option key={role}>{role}</option>
                    ))}
                  </select>
                  {removing === member.id ? (
                    <>
                      <Button
                        variant="destructive"
                        size="sm"
                        onClick={() =>
                          change(`/members/${member.id}`, { method: "DELETE" }, member.id === myId)
                        }
                      >
                        Confirm removal
                      </Button>
                      <Button variant="outline" size="sm" onClick={() => setRemoving(undefined)}>
                        Cancel
                      </Button>
                    </>
                  ) : (
                    <Button variant="outline" size="sm" onClick={() => setRemoving(member.id)}>
                      Remove
                    </Button>
                  )}
                </span>
              ) : (
                <span className="text-muted-foreground">{member.role}</span>
              )}
            </li>
          ))}
        </ul>
        {error && <ErrorNotice message={error} />}
        {admin && (
          <>
            {data.invitations.length > 0 && (
              <ul className="divide-y">
                {data.invitations.map((invitation) => (
                  <li
                    key={invitation.id}
                    className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm"
                  >
                    <span className="break-all">
                      {invitation.email} · invited as {invitation.role} · code{" "}
                      <code className="font-medium">{invitation.code}</code> ·{" "}
                      {new Date(invitation.expires_at) > new Date() ? "expires" : "expired"}{" "}
                      {new Date(invitation.expires_at).toLocaleDateString()}
                    </span>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => change(`/invitations/${invitation.id}`, { method: "DELETE" })}
                    >
                      Withdraw
                    </Button>
                  </li>
                ))}
              </ul>
            )}
            <SubmitForm
              action="Invite"
              onSubmit={async (values) => {
                await apiFetch("/invitations", { method: "POST", body: JSON.stringify(values) });
                reload();
              }}
            >
              <Field label="Email address to invite" name="email" type="email" maxLength={320} />
              <div className="grid gap-1.5">
                <Label htmlFor="role">Role</Label>
                <select id="role" name="role" defaultValue="analyst" className={SELECT}>
                  {ROLES.map((role) => (
                    <option key={role}>{role}</option>
                  ))}
                </select>
              </div>
              <p className="text-xs text-muted-foreground">
                No email is sent. Send them the code yourself, and ask them to register with this
                address and tick “Someone invited me”.
              </p>
            </SubmitForm>
          </>
        )}
      </CardContent>
    </Card>
  );
}

function Scoring({ writer }: { writer: boolean }) {
  const projects = useApi<Project[]>("/projects");
  const [chosen, setChosen] = useState("");
  const id = chosen || projects.data?.[0]?.id;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Priority scoring</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4">
        {projects.loading && <Loading />}
        {projects.error && <ErrorNotice message={projects.error} onRetry={projects.reload} />}
        {projects.data?.length === 0 && <p className="text-sm">Create a project first.</p>}
        {id && (
          <>
            <div className="grid gap-1.5">
              <Label htmlFor="project">Project</Label>
              <select id="project" value={id} onChange={(e) => setChosen(e.target.value)} className={SELECT}>
                {projects.data?.map((project) => (
                  <option key={project.id} value={project.id}>
                    {project.name}
                  </option>
                ))}
              </select>
            </div>
            <Weights key={id} projectId={id} writer={writer} />
          </>
        )}
      </CardContent>
    </Card>
  );
}

function Weights({ projectId, writer }: { projectId: string; writer: boolean }) {
  const path = `/projects/${projectId}/settings`;
  const { data, error, loading, reload } = useApi<ProjectSettings>(path);
  const [saved, setSaved] = useState(false);

  if (loading) return <Loading />;
  if (!data) return <ErrorNotice message={error ?? ""} onRetry={reload} />;
  const fields = WEIGHTS.map((name) => (
    <Field
      key={name}
      label={`Weight of ${name} (0 to 1)`}
      name={name}
      type="number"
      min={0}
      max={1}
      step="any"
      defaultValue={data.weights[name]}
      disabled={!writer}
      onChange={() => setSaved(false)}
    />
  ));
  const minimum = (
    <Field
      label="People needed before a problem counts as recurring"
      name="min_independent"
      type="number"
      min={2}
      max={100}
      defaultValue={data.min_independent}
      disabled={!writer}
      onChange={() => setSaved(false)}
    />
  );
  if (!writer) return <div className="grid gap-4">{fields}{minimum}</div>;
  return (
    <>
      <SubmitForm
        key={JSON.stringify(data)}
        action="Save scoring"
        onSubmit={async (values) => {
          const weights = Object.fromEntries(WEIGHTS.map((n) => [n, Number(values[n])]));
          await apiFetch(path, {
            method: "PUT",
            body: JSON.stringify({ weights, min_independent: Number(values.min_independent) }),
          });
          setSaved(true);
          reload();
        }}
      >
        {fields}
        {minimum}
        <p className="text-xs text-muted-foreground">
          Weights change priority at once. The minimum number of people applies from the next
          analysis.
        </p>
      </SubmitForm>
      {saved && (
        <p role="status" className="text-sm">
          Saved.
        </p>
      )}
    </>
  );
}
