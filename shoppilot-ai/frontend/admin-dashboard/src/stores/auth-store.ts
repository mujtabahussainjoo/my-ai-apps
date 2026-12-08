import { create } from "zustand";

import type { UserOut } from "@/lib/api";

interface AuthState {
  user: UserOut | null;
  setUser: (user: UserOut | null) => void;
  hasRole: (role: string) => boolean;
  can: (capability: string) => boolean;
}

/** Map frontend capabilities to the backend permission codes. */
const ROLE_MAP: Record<string, string[]> = {
  super_admin: ["*"],
  tenant_admin: [
    "tenants", "stores", "providers", "models", "agents", "prompts",
    "guardrails", "knowledge", "conversations", "tickets", "evaluations", "analytics", "logs", "finetuning", "observability",
  ],
  developer: ["stores", "providers", "models", "agents", "prompts", "guardrails", "knowledge", "evaluations", "analytics", "logs", "finetuning", "observability", "conversations", "tickets"],
  support_agent: ["conversations", "tickets", "stores", "providers", "models", "agents", "prompts", "guardrails", "knowledge", "evaluations", "analytics", "logs", "observability"],
  analyst: ["conversations", "tickets", "stores", "providers", "models", "agents", "prompts", "guardrails", "knowledge", "evaluations", "analytics", "logs", "finetuning", "observability"],
  read_only: ["conversations", "tickets", "stores", "providers", "models", "agents", "prompts", "guardrails", "knowledge", "evaluations", "analytics", "logs", "observability"],
};

export const useAuthStore = create<AuthState>((set, get) => ({
  user: null,
  setUser: (user) => set({ user }),
  hasRole: (role) => get().user?.roles.includes(role) ?? false,
  can: (capability) => {
    const user = get().user;
    if (!user) return false;
    if (user.is_platform_admin) return true;
    return user.roles.some((role) => (ROLE_MAP[role] ?? []).includes(capability));
  },
}));
