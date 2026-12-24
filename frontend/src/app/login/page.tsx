"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";

import { AuthPage, SubmitForm } from "@/components/forms";
import { Field } from "@/components/field";
import { supabase } from "@/lib/supabase";

export default function LoginPage() {
  const router = useRouter();
  return (
    <AuthPage title="Sign in">
      <SubmitForm
        action="Sign in"
        onSubmit={async ({ email, password }) => {
          const { error } = await supabase().auth.signInWithPassword({ email, password });
          if (error) throw error;
          router.replace("/dashboard");
        }}
      >
        <Field label="Email" name="email" type="email" autoComplete="email" />
        <Field label="Password" name="password" type="password" autoComplete="current-password" />
      </SubmitForm>
      <p className="text-sm">
        No account?{" "}
        <Link href="/register" className="text-primary underline">
          Register your organization
        </Link>
      </p>
    </AuthPage>
  );
}
