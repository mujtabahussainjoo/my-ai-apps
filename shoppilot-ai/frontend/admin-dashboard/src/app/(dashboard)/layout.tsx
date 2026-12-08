"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { BrandLogo } from "@/components/shared/logo";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api, absoluteUrl, type TenantOut } from "@/lib/api";
import { useAuthStore } from "@/stores/auth-store";
import { useRequireAuth } from "@/hooks/use-require-auth";

interface NavItem {
  href: string;
  label: string;
  icon: string;
  capability: string;
}

const NAV: NavItem[] = [
  { href: "/overview", label: "Overview", icon: "◧", capability: "analytics" },
  { href: "/ai-providers", label: "AI Providers", icon: "⚡", capability: "providers" },
  { href: "/agents", label: "Agents", icon: "◇", capability: "agents" },
  { href: "/tools", label: "Tool Settings", icon: "⟐", capability: "agents" },
  { href: "/knowledge-base", label: "Knowledge Base", icon: "▤", capability: "knowledge" },
  { href: "/conversations", label: "Conversations", icon: "◉", capability: "conversations" },
  { href: "/playground", label: "Agent Playground", icon: "◈", capability: "conversations" },
  { href: "/guardrails", label: "Guardrails", icon: "⬡", capability: "guardrails" },
  { href: "/evaluations", label: "Evaluations", icon: "◎", capability: "evaluations" },
  { href: "/observability", label: "Observability", icon: "◍", capability: "analytics" },
  { href: "/finetuning", label: "Fine-tuning", icon: "◆", capability: "finetuning" },
  { href: "/stores", label: "Stores", icon: "▣", capability: "stores" },
  { href: "/logs", label: "Logs", icon: "≣", capability: "logs" },
  { href: "/settings", label: "Settings", icon: "⚙", capability: "conversations" },
];

export default function DashboardLayout({ children }: { children: ReactNode }) {
  const { ready, user } = useRequireAuth();
  const pathname = usePathname();
  const router = useRouter();
  const setUser = useAuthStore((s) => s.setUser);
  const queryClient = useQueryClient();
  const [dark, setDark] = useState(false);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    // Theme restoration from localStorage (client-only); safe to set here.
    const stored = localStorage.getItem("shoppilot-theme");
    const prefersDark = stored === "dark";
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (prefersDark !== dark) setDark(prefersDark);
    document.documentElement.classList.toggle("dark", prefersDark);
  }, [dark]);

  const toggleTheme = () => {
    const next = !dark;
    setDark(next);
    localStorage.setItem("shoppilot-theme", next ? "dark" : "light");
    document.documentElement.classList.toggle("dark", next);
  };

  const logout = useMutation({
    mutationFn: () => api.logout(),
    onSuccess: () => {
      setUser(null);
      queryClient.clear();
      router.push("/login");
    },
  });

  const visibleNav = NAV.filter((item) => user === null || useAuthStore.getState().can(item.capability));

  // Tenant branding (uploaded logo); platform admins without a tenant see the default mark.
  const tenantId = user?.tenant_id ?? null;
  const tenant = useQuery<TenantOut, Error>({
    queryKey: ["tenant", tenantId],
    queryFn: () => api.tenant(tenantId as string),
    enabled: tenantId !== null,
    staleTime: 60_000,
  });

  if (!ready) {
    return (
      <div className="flex min-h-dvh items-center justify-center bg-neutral-50 dark:bg-neutral-950">
        <p className="text-sm text-neutral-500">Loading dashboard…</p>
      </div>
    );
  }

  return (
    <div className="min-h-dvh bg-neutral-50 dark:bg-neutral-950">
      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-64 transform border-r border-neutral-200 bg-white transition-transform dark:border-neutral-800 dark:bg-neutral-900 lg:translate-x-0 ${
          open ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex h-16 items-center gap-2.5 border-b border-neutral-200 px-5 dark:border-neutral-800">
          <BrandLogo
            src={tenant.data?.logo_url ? absoluteUrl(tenant.data.logo_url) : null}
            className="h-8 w-8 shrink-0"
          />
          <span className="text-sm font-semibold tracking-wide text-indigo-600 dark:text-indigo-400">
            ShopPilot AI
          </span>
        </div>
        <nav className="space-y-1 p-3">
          {visibleNav.map((item) => {
            const active = pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setOpen(false)}
                className={`flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition ${
                  active
                    ? "bg-indigo-50 font-medium text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300"
                    : "text-neutral-600 hover:bg-neutral-100 dark:text-neutral-400 dark:hover:bg-neutral-800"
                }`}
              >
                <span aria-hidden className="text-base">{item.icon}</span>
                {item.label}
              </Link>
            );
          })}
        </nav>
        <div className="absolute inset-x-0 bottom-0 border-t border-neutral-200 p-4 dark:border-neutral-800">
          <p className="truncate text-xs text-neutral-500 dark:text-neutral-400">{user?.email}</p>
          <div className="mt-1 flex items-center gap-2">
            <Badge tone={user?.is_platform_admin ? "info" : "neutral"}>
              {user?.roles[0]?.replace("_", " ") ?? "user"}
            </Badge>
            <Button variant="ghost" size="sm" onClick={() => logout.mutate()}>
              Sign out
            </Button>
          </div>
        </div>
      </aside>

      {/* Header */}
      <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-neutral-200 bg-white/90 px-4 backdrop-blur dark:border-neutral-800 dark:bg-neutral-900/90 lg:pl-72">
        <Button variant="ghost" size="sm" className="lg:hidden" onClick={() => setOpen((v) => !v)}>
          ☰
        </Button>
        <div className="flex-1" />
        <Button variant="ghost" size="sm" onClick={toggleTheme} aria-label="Toggle theme">
          {dark ? "☀" : "☾"}
        </Button>
      </header>

      {/* Content */}
      <main className="px-4 py-8 lg:pl-72">{children}</main>

      {open ? (
        <button
          aria-label="Close menu"
          className="fixed inset-0 z-30 bg-black/30 lg:hidden"
          onClick={() => setOpen(false)}
        />
      ) : null}
    </div>
  );
}
