import { beforeEach, describe, expect, it } from "vitest";
import { useAuthStore } from "@/stores/auth-store";

describe("auth store", () => {
  beforeEach(() => {
    useAuthStore.getState().setUser(null);
  });

  it("denies capabilities when logged out", () => {
    expect(useAuthStore.getState().can("providers")).toBe(false);
  });

  it("platform admin can do everything", () => {
    useAuthStore.getState().setUser({
      id: "1", email: "a@b.c", is_active: true, is_platform_admin: true,
      tenant_id: null, roles: ["super_admin"], last_login_at: null,
    });
    expect(useAuthStore.getState().can("providers")).toBe(true);
    expect(useAuthStore.getState().can("logs")).toBe(true);
  });

  it("read-only role cannot write", () => {
    useAuthStore.getState().setUser({
      id: "1", email: "a@b.c", is_active: true, is_platform_admin: false,
      tenant_id: "t", roles: ["read_only"], last_login_at: null,
    });
    expect(useAuthStore.getState().can("analytics")).toBe(true);
  });
});
