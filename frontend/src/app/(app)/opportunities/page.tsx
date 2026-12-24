"use client";

import { useMe } from "@/components/auth-gate";
import { OpportunityCard } from "@/components/opportunity-card";
import { Empty, ErrorNotice, Loading } from "@/components/states";
import type { Opportunity } from "@/lib/opportunities";
import { useApi } from "@/lib/use-api";

export default function OpportunitiesPage() {
  const me = useMe();
  const { data, error, loading, reload } = useApi<Opportunity[]>("/opportunities");

  return (
    <>
      <h1 className="text-2xl font-semibold">Opportunities</h1>
      <p className="text-sm text-muted-foreground">
        AI proposals from approved investigations, highest rank first. The rank combines the
        AI&apos;s estimates of impact, complexity, cost and time with the number of people and the
        strength of the evidence.
      </p>
      {loading && <Loading />}
      {error && <ErrorNotice message={error} onRetry={reload} />}
      {data?.length === 0 && (
        <Empty>No proposals yet. Approve an investigation, then ask it to propose improvements.</Empty>
      )}
      {data?.map((item) => (
        <OpportunityCard
          key={item.id}
          item={item}
          writer={me.role !== "viewer"}
          linked
          onChanged={reload}
        />
      ))}
    </>
  );
}
