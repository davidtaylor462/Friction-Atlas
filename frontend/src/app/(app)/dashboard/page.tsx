"use client";

import Link from "next/link";

import { Empty, ErrorNotice, Loading } from "@/components/states";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { Dashboard } from "@/lib/api";
import { useApi } from "@/lib/use-api";

const ACTIONS: Record<string, string> = {
  "organization.created": "Organization created",
  "project.created": "Project created",
  "project.updated": "Project updated",
};

export default function DashboardPage() {
  const { data, error, loading, reload } = useApi<Dashboard>("/dashboard");

  return (
    <>
      <h1 className="text-2xl font-semibold">Dashboard</h1>
      {loading && <Loading />}
      {error && <ErrorNotice message={error} onRetry={reload} />}
      {data && (
        <>
          <Card className="max-w-xs">
            <CardHeader>
              <CardTitle className="text-sm font-medium text-muted-foreground">Projects</CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-4xl font-semibold tabular-nums">{data.project_count}</p>
              <Link href="/projects" className="text-sm text-primary underline">
                {data.project_count ? "View projects" : "Create your first project"}
              </Link>
            </CardContent>
          </Card>
          <Empty>
            Friction patterns and investigations appear here once experience data can be uploaded
            and analyzed. Nothing has been analyzed yet.
          </Empty>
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
