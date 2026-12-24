"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { Empty, ErrorNotice, Loading } from "@/components/states";
import { Label } from "@/components/ui/label";
import { cellAt, shade, type FrictionMap } from "@/lib/insight";
import { useApi } from "@/lib/use-api";

const words = (value: string) => value.replaceAll("_", " ");

export default function MapPage() {
  const { id } = useParams<{ id: string }>();
  const [category, setCategory] = useState("");
  const { data, error, loading, reload } = useApi<FrictionMap>(
    `/projects/${encodeURIComponent(id)}/map${category ? `?category=${encodeURIComponent(category)}` : ""}`,
  );
  const most = Math.max(0, ...(data?.cells.map((c) => c.reports) ?? []));

  return (
    <>
      <Link href={`/projects/${id}`} className="text-sm text-primary underline">
        Back to the project
      </Link>
      <h1 className="text-2xl font-semibold">Friction map</h1>
      <p className="text-sm text-muted-foreground">
        Reports in friction patterns, by service and by stage of the journey. Stages and severity are
        AI-rated.
      </p>
      {loading && <Loading />}
      {error && <ErrorNotice message={error} onRetry={reload} />}
      {data && data.categories.length > 0 && (
        <div className="grid max-w-xs gap-1.5">
          <Label htmlFor="category">Category</Label>
          <select
            id="category"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="h-9 rounded-lg border border-input bg-card px-2"
          >
            <option value="">All categories</option>
            {data.categories.map((name) => (
              <option key={name} value={name}>
                {words(name)}
              </option>
            ))}
          </select>
        </div>
      )}
      {data && data.cells.length === 0 && (
        <Empty>Nothing to map yet. Run an analysis of this project first.</Empty>
      )}
      {data && data.cells.length > 0 && (
        <div className="overflow-x-auto rounded-lg border bg-card">
          <table className="w-full border-collapse text-sm">
            <thead>
              <tr>
                <th scope="col" className="p-2 text-left">
                  Service
                </th>
                {data.stages.map((stage) => (
                  <th key={stage} scope="col" className="p-2 text-left capitalize">
                    {words(stage)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.services.map((service) => (
                <tr key={service} className="border-t align-top">
                  <th scope="row" className="p-2 text-left font-medium">
                    {service}
                  </th>
                  {data.stages.map((stage) => {
                    const cell = cellAt(data, service, stage);
                    return (
                      <td
                        key={stage}
                        className="min-w-36 p-2"
                        style={{
                          backgroundColor: `color-mix(in oklab, var(--primary) ${Math.round(shade(cell?.reports ?? 0, most) * 100)}%, transparent)`,
                        }}
                      >
                        {cell ? (
                          <details>
                            <summary className="cursor-pointer">
                              <strong>{cell.reports}</strong> {cell.reports === 1 ? "report" : "reports"}
                              <span className="block text-xs">
                                {cell.people} {cell.people === 1 ? "person" : "people"} · severity{" "}
                                {cell.severity}
                              </span>
                            </summary>
                            <ul className="mt-1 grid gap-1 text-xs">
                              {cell.patterns.map((pattern) => (
                                <li key={pattern.id}>
                                  <Link href={`/patterns/${pattern.id}`} className="underline">
                                    {pattern.title}
                                  </Link>
                                </li>
                              ))}
                            </ul>
                          </details>
                        ) : (
                          <span aria-label="No reports">–</span>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
