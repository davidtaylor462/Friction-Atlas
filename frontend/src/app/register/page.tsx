"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { AuthPage, SubmitForm } from "@/components/forms";
import { Field } from "@/components/field";
import { apiFetch } from "@/lib/api";
import { supabase } from "@/lib/supabase";

export default function RegisterPage() {
  const router = useRouter();
  const [confirmEmail, setConfirmEmail] = useState(false);

  return (
    <AuthPage title="Register your organization">
      {confirmEmail ? (
        <p role="status">
          Check your email to confirm your account, then sign in to finish setting up.
        </p>
      ) : (
        <SubmitForm
          action="Create account"
          onSubmit={async (values) => {
            const { data, error } = await supabase().auth.signUp({
              email: values.email,
              password: values.password,
              options: { data: { name: values.name } },
            });
            if (error) throw error;
            if (!data.session) return setConfirmEmail(true);
            try {
              await apiFetch("/organizations", {
                method: "POST",
                body: JSON.stringify({
                  name: values.name,
                  organization_name: values.organization_name,
                  industry: values.industry,
                }),
              });
            } catch {
              // The account exists; the dashboard asks for the organization again.
            }
            router.replace("/dashboard");
          }}
        >
          <Field label="Your name" name="name" autoComplete="name" maxLength={200} />
          <Field label="Email" name="email" type="email" autoComplete="email" />
          <Field
            label="Password (at least 8 characters)"
            name="password"
            type="password"
            minLength={8}
            autoComplete="new-password"
          />
          <Field label="Organization name" name="organization_name" maxLength={200} />
          <Field label="Industry" name="industry" defaultValue="municipal" maxLength={200} />
        </SubmitForm>
      )}
      <p className="text-sm">
        Already registered?{" "}
        <Link href="/login" className="text-primary underline">
          Sign in
        </Link>
      </p>
    </AuthPage>
  );
}
