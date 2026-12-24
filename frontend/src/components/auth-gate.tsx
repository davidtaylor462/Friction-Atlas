"use client";

import { useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState } from "react";

import { AuthPage, SubmitForm } from "@/components/forms";
import { Field } from "@/components/field";
import { ErrorNotice, Loading } from "@/components/states";
import { Button } from "@/components/ui/button";
import { apiFetch, type Me } from "@/lib/api";
import { isConfigured, supabase } from "@/lib/supabase";
import { useApi } from "@/lib/use-api";

type Member = Me & { organization: NonNullable<Me["organization"]> };

const MeContext = createContext<Member | null>(null);

export function useMe(): Member {
  const me = useContext(MeContext);
  if (!me) throw new Error("useMe must be used inside AuthGate");
  return me;
}

export function signOut() {
  return supabase().auth.signOut({ scope: "local" });
}

/** Renders children only for a signed-in user who belongs to an organization. */
export function AuthGate({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [userId, setUserId] = useState<string>();

  useEffect(() => {
    if (!isConfigured) return router.replace("/login");
    const { data } = supabase().auth.onAuthStateChange((_event, session) => {
      setUserId(session?.user.id);
      if (!session) router.replace("/login");
    });
    return () => data.subscription.unsubscribe();
  }, [router]);

  // Keyed by user: if another tab signs someone else in, nothing from the previous user survives.
  return userId ? <Membership key={userId}>{children}</Membership> : <Loading />;
}

function Membership({ children }: { children: React.ReactNode }) {
  const { data: me, error, reload } = useApi<Me>("/me");

  if (error) {
    return (
      <div className="grid justify-items-start gap-3 p-8">
        <ErrorNotice message={error} onRetry={reload} />
        <Button variant="ghost" onClick={signOut}>
          Sign out
        </Button>
      </div>
    );
  }
  if (!me) return <Loading />;
  if (!me.organization) return <FinishSetup me={me} onDone={reload} />;
  return <MeContext.Provider value={me as Member}>{children}</MeContext.Provider>;
}

function FinishSetup({ me, onDone }: { me: Me; onDone: () => void }) {
  return (
    <AuthPage title="Finish setting up your organization">
      <SubmitForm
        action="Create organization"
        onSubmit={async (values) => {
          await apiFetch("/organizations", { method: "POST", body: JSON.stringify(values) });
          onDone();
        }}
      >
        <Field label="Your name" name="name" defaultValue={me.name} maxLength={200} />
        <Field label="Organization name" name="organization_name" maxLength={200} />
        <Field label="Industry" name="industry" defaultValue="municipal" maxLength={200} />
      </SubmitForm>
      <Button variant="ghost" onClick={signOut}>
        Sign out
      </Button>
    </AuthPage>
  );
}
