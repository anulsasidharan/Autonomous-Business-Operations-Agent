"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState, type FormEvent } from "react";
import { API_BASE_URL, api, DEMO_MODE, setSession } from "@/lib/api";
import type { Role } from "@/lib/types";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select } from "@/components/ui/Field";

const ROLE_HINTS: Record<Role, string> = {
  admin: "Full access: approve any action, change settings, view the audit log.",
  operator: "Run workflows, approve replies and CRM updates, manage leads.",
  viewer: "Read-only access to dashboards, leads and workflows.",
};

function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const [email, setEmail] = useState("operator@meridian.demo");
  const [role, setRole] = useState<Role>("operator");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const expired = params.get("reason") === "expired";

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const result = await api.auth.demoLogin(email, role);
      setSession(result.access_token, result.user);
      router.replace("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-card">
      <div className="mb-6 flex items-center gap-3">
        <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-slate-900 text-accent-500">
          <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
            <path d="M5 18V6l7 6 7-6v12" />
          </svg>
        </span>
        <div>
          <h1 className="text-lg font-semibold text-slate-900">Meridian Ops Center</h1>
          <p className="text-sm text-slate-500">Autonomous business operations agent</p>
        </div>
      </div>

      {expired && <p className="mb-4 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800 ring-1 ring-inset ring-amber-200">Your session expired. Please sign in again.</p>}

      {DEMO_MODE ? (
        <form onSubmit={onSubmit} className="space-y-4">
          <p className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600 ring-1 ring-inset ring-slate-200">
            <span className="font-medium text-slate-800">Demo mode.</span> A signed JWT is issued by the backend for a seeded demo user. No password required.
          </p>
          <Field label="Email">
            <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          </Field>
          <Field label="Role" hint={ROLE_HINTS[role]}>
            <Select value={role} onChange={(e) => setRole(e.target.value as Role)}>
              <option value="admin">Admin</option>
              <option value="operator">Operator</option>
              <option value="viewer">Viewer</option>
            </Select>
          </Field>
          {error && (
            <p className="rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700 ring-1 ring-inset ring-rose-200">
              {error}. Is the backend running at <code>{API_BASE_URL}</code>?
            </p>
          )}
          <Button type="submit" className="w-full" loading={busy}>
            Sign in to demo workspace
          </Button>
        </form>
      ) : (
        <div className="space-y-3 text-sm text-slate-600">
          <p>
            Demo mode is disabled. This deployment expects <span className="font-medium">Supabase Auth</span>. Configure{" "}
            <code className="rounded bg-slate-100 px-1">NEXT_PUBLIC_SUPABASE_URL</code> and{" "}
            <code className="rounded bg-slate-100 px-1">NEXT_PUBLIC_SUPABASE_ANON_KEY</code>, then wire the Supabase client in{" "}
            <code className="rounded bg-slate-100 px-1">lib/api.ts</code> (PRODUCTION EXTENSION).
          </p>
          <p className="text-xs text-slate-500">Set NEXT_PUBLIC_DEMO_MODE=true to use the demo login instead.</p>
        </div>
      )}
      <p className="mt-6 text-center text-xs text-slate-400">Backend: {API_BASE_URL}</p>
    </div>
  );
}

export default function LoginPage() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
      <Suspense fallback={null}>
        <LoginForm />
      </Suspense>
    </main>
  );
}
