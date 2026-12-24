"use client";

import { useState } from "react";

import { ErrorNotice } from "@/components/states";
import { Button } from "@/components/ui/button";
import { isConfigured } from "@/lib/supabase";

/** Runs `onSubmit` once at a time and shows whatever it throws. */
export function SubmitForm({
  action,
  onSubmit,
  children,
}: {
  action: string;
  onSubmit: (values: Record<string, string>, data: FormData) => Promise<void>;
  children: React.ReactNode;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    setBusy(true);
    setError(undefined);
    try {
      const data = new FormData(form);
      await onSubmit(Object.fromEntries(data) as Record<string, string>, data);
      form.reset();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="grid gap-4">
      {children}
      {error && <ErrorNotice message={error} />}
      <Button type="submit" disabled={busy}>
        {busy ? "Working…" : action}
      </Button>
    </form>
  );
}

export function AuthPage({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <main className="mx-auto grid max-w-sm gap-6 px-4 py-16">
      <div>
        <p className="text-sm font-semibold tracking-wide text-primary">FRICTION ATLAS</p>
        <h1 className="mt-1 text-2xl font-semibold">{title}</h1>
      </div>
      {isConfigured ? (
        children
      ) : (
        <ErrorNotice message="The app is not configured. Copy frontend/.env.example to frontend/.env.local, fill it in and restart." />
      )}
    </main>
  );
}
