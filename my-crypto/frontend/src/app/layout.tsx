"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import "./globals.css";
import { usePathname, useRouter } from "next/navigation";
import { clearTokens, isLoggedIn } from "@/lib/api";
import { CurrencyToggle } from "@/components/ui";

const PRIMARY_NAV: { href: string; label: string; badge?: string }[] = [
  { href: "/", label: "Overview" },
  { href: "/markets", label: "Markets" },
  { href: "/demo", label: "Demo Trading" },
  { href: "/performance", label: "Performance" },
  { href: "/risk", label: "Risk" },
  { href: "/settings", label: "Settings" },
];

const ADVANCED_NAV: { href: string; label: string; badge?: string }[] = [
  { href: "/scanner", label: "Market Scanner" },
  { href: "/recommendations", label: "AI Recommendations" },
  { href: "/agents", label: "Agent Activity" },
  { href: "/evolution", label: "Self-Evolution" },
  { href: "/charts", label: "Charts" },
  { href: "/positions", label: "Open Positions" },
  { href: "/history", label: "Trade History" },
  { href: "/exchanges", label: "Exchanges" },
  { href: "/live", label: "Live Terminal", badge: "LIVE" },
];

export default function RootLayout({ children }: { children: React.ReactNode }) {
  const [authed, setAuthed] = useState<boolean | null>(null);
  const pathname = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [advancedOpen, setAdvancedOpen] = useState(false);

  useEffect(() => {
    setAuthed(isLoggedIn() || pathname === "/login");
  }, [pathname]);

  useEffect(() => {
    if (authed === false && pathname !== "/login") router.push("/login");
  }, [authed, pathname, router]);

  useEffect(() => {
    if (ADVANCED_NAV.some((item) => pathname.startsWith(item.href) && item.href !== "/")) setAdvancedOpen(true);
  }, [pathname]);

  if (pathname === "/login") {
    return <html lang="en"><body>{children}</body></html>;
  }

  if (authed === null) {
    return (
      <html lang="en">
        <body>
          <div className="flex h-screen items-center justify-center text-[#8b98ad]">Loading…</div>
        </body>
      </html>
    );
  }

  return (
    <html lang="en">
      <body>
        <div className="flex min-h-screen">
          <aside
            className={`fixed z-40 h-full w-56 shrink-0 overflow-y-auto border-r border-[#232c3d] bg-[#0d1219] transition-transform lg:static lg:translate-x-0 ${open ? "translate-x-0" : "-translate-x-full"}`}
          >
            <div className="flex items-center justify-between border-b border-[#232c3d] px-4 py-4">
              <div className="flex items-center gap-2">
                <span className="text-lg">◆</span>
                <div>
                  <div className="text-sm font-semibold leading-tight">CryptoIntel</div>
                  <div className="text-[10px] uppercase tracking-wider text-[#8b98ad]">Spot Trading AI</div>
                </div>
              </div>
              <CurrencyToggle />
            </div>
            <nav className="px-2 py-3">
              {PRIMARY_NAV.map((item) => {
                const active = pathname === item.href || (item.href !== "/" && pathname.startsWith(item.href));
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => setOpen(false)}
                    className={`flex items-center justify-between rounded px-2 py-1.5 text-sm transition ${
                      active ? "bg-blue-600/15 text-blue-400" : "text-[#8b98ad] hover:bg-[#171e2b] hover:text-white"
                    }`}
                  >
                    <span>{item.label}</span>
                    {item.badge && (
                      <span className="rounded bg-red-500/15 px-1 text-[9px] font-bold text-red-400">{item.badge}</span>
                    )}
                  </Link>
                );
              })}
              <button
                onClick={() => setAdvancedOpen(!advancedOpen)}
                className="mt-3 flex w-full items-center justify-between rounded px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-[#5b687c] hover:text-[#8b98ad]"
              >
                <span>Advanced</span>
                <span>{advancedOpen ? "▾" : "▸"}</span>
              </button>
              {advancedOpen &&
                ADVANCED_NAV.map((item) => {
                  const active = pathname.startsWith(item.href);
                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      onClick={() => setOpen(false)}
                      className={`flex items-center justify-between rounded px-2 py-1.5 text-sm transition ${
                        active ? "bg-blue-600/15 text-blue-400" : "text-[#8b98ad] hover:bg-[#171e2b] hover:text-white"
                      }`}
                    >
                      <span>{item.label}</span>
                      {item.badge && (
                        <span className="rounded bg-red-500/15 px-1 text-[9px] font-bold text-red-400">{item.badge}</span>
                      )}
                    </Link>
                  );
                })}
            </nav>
            <div className="border-t border-[#232c3d] px-4 py-3">
              <button
                onClick={() => {
                  clearTokens();
                  router.push("/login");
                }}
                className="text-xs text-[#8b98ad] hover:text-red-400"
              >
                Sign out
              </button>
            </div>
          </aside>
          <main className="min-w-0 flex-1 p-4 lg:p-6">
            <button
              className="mb-3 rounded border border-[#232c3d] px-2 py-1 text-xs lg:hidden"
              onClick={() => setOpen(!open)}
            >
              ☰ Menu
            </button>
            {children}
          </main>
        </div>
      </body>
    </html>
  );
}
