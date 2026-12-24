"use client";

import Link from "next/link";
import { useEffect } from "react";

import { Empty, ErrorNotice, Loading } from "@/components/states";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { Dashboard } from "@/lib/api";
import { investigationStatus } from "@/lib/investigations";
import { statusLabel } from "@/lib/patterns";
import { useApi } from "@/lib/use-api";

const ACTIONS: Record<string, string> = {
  "organization.created": "Organization created",
  "project.created": "Project created",
  "project.updated": "Project updated",
  "source.uploaded": "File uploaded",
  "source.processed": "File processed",
  "source.retried": "Processing retried",
  "experience.added": "Experience added",
  "original.viewed": "Unredacted text viewed",
  "analysis.started": "Analysis started",
  "analysis.completed": "Analysis completed",
  "investigation.started": "Investigation started",
  "investigation.completed": "Investigation completed",
  "review.recorded": "Review decision recorded",
  "investigation.approved": "Investigation approved",
  "investigation.rejected": "Investigation rejected",
  "report.exported": "Report exported",
  "source.deleted": "Data source deleted",
  "source.expired": "Data source removed by retention",
  "project.deleted": "Project deleted",
  "project.settings_changed": "Project scoring changed",
  "settings.updated": "Organization settings changed",
  "member.invited": "Member invited",
  "member.joined": "Member joined",
  "member.role_changed": "Member role changed",
  "member.removed": "Member removed",
  "invitation.withdrawn": "Invitation withdrawn",
  "opportunities.requested": "Proposals requested",
  "opportunities.proposed": "Proposals written",
  "opportunity.accepted": "Proposal accepted",
  "opportunity.dismissed": "Proposal dismissed",
  "opportunity.proposed": "Proposal reopened",
};

export default function DashboardPage() {
  const { data, error, loading, reload } = useApi<Dashboard>("/dashboard");

  const active = (data?.investigations_active ?? 0) > 0;
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(reload, 5000);
    return () => clearInterval(timer);
  }, [active, reload]);

  return (
    <>
      <h1 className="text-2xl font-semibold">Dashboard</h1>
      {loading && <Loading />}
      {error && <ErrorNotice message={error} onRetry={reload} />}
      {data && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <Stat label="Projects" value={data.project_count}>
              <Link href="/projects" className="text-sm text-primary underline">
                {data.project_count ? "View projects" : "Create your first project"}
              </Link>
            </Stat>
            <Stat label="Experiences analyzed" value={data.analyzed_count}>
              <span className="text-sm text-muted-foreground">
                of {data.experience_count} collected
              </span>
            </Stat>
            <Stat label="Friction patterns" value={data.pattern_count}>
              <span className="text-sm text-muted-foreground">{data.recurring_count} recurring</span>
            </Stat>
            <Stat label="Investigations in progress" value={data.investigations_active}>
              <span className="text-sm text-muted-foreground">Running or waiting</span>
            </Stat>
            <Stat label="Awaiting your review" value={data.investigations_to_review}>
              <span className="text-sm text-muted-foreground">Finished, not yet decided</span>
            </Stat>
            <Stat label="Approved findings" value={data.approved_findings}>
              <Link href="/reports" className="text-sm text-primary underline">
                View reports
              </Link>
            </Stat>
          </div>
          {data.top_patterns.length === 0 ? (
            <Empty>No friction patterns yet. Add experiences to a project, then run an analysis.</Empty>
          ) : (
            <Patterns title="Highest priority problems" patterns={data.top_patterns} />
          )}
          {data.emerging_patterns.length > 0 && (
            <Patterns title="Emerging patterns" patterns={data.emerging_patterns} />
          )}
          {data.recent_investigations.length > 0 && (
            <section className="grid gap-2">
              <h2 className="text-lg font-semibold">Recent investigations</h2>
              <ul className="divide-y rounded-lg border bg-card">
                {data.recent_investigations.map((i) => (
                  <li key={i.id} className="px-4 py-3 text-sm break-words">
                    <Link href={`/investigations/${i.id}`} className="text-primary underline">
                      {i.pattern_title}
                    </Link>{" "}
                    <span className="text-muted-foreground">{investigationStatus(i)}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
          <section className="grid gap-2">
            <h2 className="text-lg font-semibold">Recent activity</h2>
            {data.recent_activity.length === 0 ? (
              <Empty>No activity yet.</Empty>
            ) : (
              <ul className="divide-y rounded-lg border bg-card">
                {data.recent_activity.map((item) => (
                  <li
                    key={`${item.created_at}-${item.resource_id}`}
                    className="flex flex-wrap justify-between gap-2 px-4 py-3 text-sm"
                  >
                    <span>{ACTIONS[item.action] ?? item.action}</span>
                    <time dateTime={item.created_at} className="text-muted-foreground">
                      {new Date(item.created_at).toLocaleString()}
                    </time>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </>
  );
}

function Patterns({ title, patterns }: { title: string; patterns: Dashboard["top_patterns"] }) {
  return (
    <section className="grid gap-2">
      <h2 className="text-lg font-semibold">{title}</h2>
      <ul className="divide-y rounded-lg border bg-card">
        {patterns.map((pattern) => (
          <li key={pattern.id} className="px-4 py-3 text-sm break-words">
            <Link href={`/patterns/${pattern.id}`} className="font-medium text-primary underline">
              {pattern.title}
            </Link>
            <span className="block text-muted-foreground">
              {statusLabel(pattern.status)} · evidence {pattern.evidence_strength}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Stat({
  label,
  value,
  children,
}: {
  label: string;
  value: number;
  children: React.ReactNode;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm font-medium text-muted-foreground">{label}</CardTitle>
      </CardHeader>
      <CardContent>
        <p className="text-4xl font-semibold tabular-nums">{value}</p>
        {children}
      </CardContent>
    </Card>
  );
}
