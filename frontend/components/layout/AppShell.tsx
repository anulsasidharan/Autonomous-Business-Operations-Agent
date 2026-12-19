"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { API_BASE_URL, api, clearSession, getStoredUser, getToken, NetworkError } from "@/lib/api";
import type { User } from "@/lib/types";
import { cn } from "@/lib/cn";
import { initials } from "@/lib/format";
import { NAV_ITEMS } from "./nav";
import { Icon } from "./Icon";
import { Spinner } from "@/components/ui/Button";

/**
 * Authenticated application frame: sidebar + topbar + backend status banner.
 * TEACHING POINT: the guard is client-side because the demo stores the JWT in
 * localStorage. With Supabase Auth you would use cookies + middleware instead.
 */
export function AppShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);
  const [backendDown, setBackendDown] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    const token = getToken();
    if (!token) {
      router.replace("/login");
      return;
    }
    setUser(getStoredUser());
    api.auth
      .me()
      .then((me) => {
        setUser(me);
        setBackendDown(false);
      })
      .catch((err) => {
        if (err instanceof NetworkError) setBackendDown(true);
      })
      .finally(() => setChecking(false));
  }, [router]);

  // Re-check backend reachability periodically while it is down.
  useEffect(() => {
    if (!backendDown) return;
    const id = window.setInterval(() => {
      api.health.basic().then(() => setBackendDown(false)).catch(() => undefined);
    }, 5000);
    return () => window.clearInterval(id);
  }, [backendDown]);

  useEffect(() => setMobileOpen(false), [pathname]);

  function logout() {
    clearSession();
    router.replace("/login");
  }

  if (checking && !user) {
    return (
      <div className="flex h-screen items-center justify-center text-slate-500">
        <Spinner className="mr-2" /> Loading workspace…
      </div>
    );
  }

  const nav = (
    <nav className="flex-1 space-y-0.5 px-3">
      {NAV_ITEMS.map((item) => {
        const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
        return (
          <Link
            key={item.href}
            href={item.href}
            className={cn(
              "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition",
              active ? "bg-accent-50 text-accent-700" : "text-slate-600 hover:bg-slate-100 hover:text-slate-900",
            )}
          >
            <Icon name={item.icon} className={cn("h-4 w-4", active ? "text-accent-600" : "text-slate-400")} />
            {item.label}
          </Link>
        );
      })}
    </nav>
  );

  return (
    <div className="flex min-h-screen">
      {/* Desktop sidebar */}
      <aside className="hidden w-60 shrink-0 flex-col border-r border-slate-200 bg-white lg:flex">
        <Brand />
        {nav}
        <UserBox user={user} onLogout={logout} />
      </aside>

      {/* Mobile sidebar */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div className="absolute inset-0 bg-slate-900/40" onClick={() => setMobileOpen(false)} />
          <aside className="relative flex w-64 flex-col bg-white shadow-xl">
            <Brand />
            {nav}
            <UserBox user={user} onLogout={logout} />
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-slate-200 bg-white/90 px-4 backdrop-blur sm:px-6">
          <div className="flex items-center gap-3">
            <button type="button" className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 lg:hidden" onClick={() => setMobileOpen(true)} aria-label="Open navigation">
              <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2">
                <path strokeLinecap="round" d="M4 6h16M4 12h16M4 18h16" />
              </svg>
            </button>
            <p className="text-sm text-slate-500">
              <span className="font-medium text-slate-900">Meridian Solutions</span> · Operations control center
            </p>
          </div>
          <div className="flex items-center gap-3 text-xs text-slate-500">
            <span className={cn("hidden items-center gap-1.5 sm:inline-flex", backendDown ? "text-rose-600" : "text-emerald-600")}>
              <span className={cn("h-1.5 w-1.5 rounded-full", backendDown ? "bg-rose-500" : "bg-emerald-500")} />
              {backendDown ? "Backend offline" : "Backend connected"}
            </span>
            {user && (
              <span className="rounded-md bg-slate-100 px-2 py-0.5 font-medium capitalize text-slate-700">{user.role}</span>
            )}
          </div>
        </header>

        {backendDown && (
          <div className="border-b border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-800 sm:px-6">
            Backend unreachable at <code className="rounded bg-amber-100 px-1">{API_BASE_URL}</code>. Start it with{" "}
            <code className="rounded bg-amber-100 px-1">make backend</code> or <code className="rounded bg-amber-100 px-1">docker compose up</code>. Retrying…
          </div>
        )}

        <main className="flex-1 px-4 py-6 sm:px-6 lg:px-8">{children}</main>
      </div>
    </div>
  );
}

function Brand() {
  return (
    <div className="flex h-14 items-center gap-2.5 border-b border-slate-100 px-5">
      <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-accent-600 text-white">
        <svg viewBox="0 0 24 24" className="h-4 w-4" aria-hidden>
          <path d="M5 18V6l7 6 7-6v12" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </span>
      <div>
        <p className="text-sm font-semibold leading-none text-slate-900">Meridian Ops</p>
        <p className="mt-0.5 text-[11px] text-slate-500">Operations control center</p>
      </div>
    </div>
  );
}

function UserBox({ user, onLogout }: { user: User | null; onLogout: () => void }) {
  return (
    <div className="border-t border-slate-100 p-3">
      <div className="flex items-center gap-3 rounded-lg px-2 py-1.5">
        <span className="flex h-8 w-8 items-center justify-center rounded-full bg-slate-200 text-xs font-semibold text-slate-700">
          {initials(user?.full_name || user?.email)}
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium text-slate-900">{user?.full_name || "Demo user"}</p>
          <p className="truncate text-xs text-slate-500">{user?.email}</p>
        </div>
        <button type="button" onClick={onLogout} className="rounded-md p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700" aria-label="Sign out" title="Sign out">
          <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2">
            <path strokeLinecap="round" strokeLinejoin="round" d="M15 12H4m0 0 3-3m-3 3 3 3M11 4h7a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-7" />
          </svg>
        </button>
      </div>
    </div>
  );
}
