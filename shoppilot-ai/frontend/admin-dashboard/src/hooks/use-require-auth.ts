"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import { useAuthStore } from "@/stores/auth-store";
import type { UserOut } from "@/lib/api";

/** Session guard: verifies the session server-side on dashboard load. */
export function useRequireAuth(): { user: UserOut | null; ready: boolean } {
  const router = useRouter();
  const { user, setUser } = useAuthStore();
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const me = await api.me();
        if (!cancelled) {
          setUser(me);
          setReady(true);
        }
      } catch {
        if (!cancelled) router.push("/login");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [setUser, router]);

  return { user, ready };
}
