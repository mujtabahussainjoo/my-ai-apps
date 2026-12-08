"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { BrandLogo } from "@/components/shared/logo";
import { PageHeader } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { request, upload } from "@/lib/api";
import { absoluteUrl, api, type TenantOut } from "@/lib/api";
import { useAuthStore } from "@/stores/auth-store";

interface AdminUser {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  is_platform_admin: boolean;
  roles: string[];
  last_login_at: string | null;
}

const ASSIGNABLE_ROLES = [
  { value: "tenant_admin", label: "Tenant admin — full workspace access" },
  { value: "developer", label: "Developer — integrations and AI config" },
  { value: "support_agent", label: "Support agent — conversations and tickets" },
  { value: "analyst", label: "Analyst — read-only analytics" },
  { value: "read_only", label: "Read only" },
];

function AdminUsersCard() {
  const can = useAuthStore((s) => s.can);
  const isPlatformAdmin = useAuthStore((s) => s.user?.is_platform_admin ?? false);
  const queryClient = useQueryClient();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("support_agent");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const users = useQuery<{ items: AdminUser[]; total: number }>({
    queryKey: ["users"],
    queryFn: () => request("/users?page=1&page_size=50"),
  });

  const createUser = useMutation({
    mutationFn: (payload: { full_name: string; email: string; password: string; roles: string[] }) =>
      request<AdminUser>("/users", { method: "POST", body: JSON.stringify(payload) }),
    onSuccess: (created) => {
      setMessage({ ok: true, text: `${created.email} can now sign in with the password you set.` });
      setFullName("");
      setEmail("");
      setPassword("");
      void queryClient.invalidateQueries({ queryKey: ["users"] });
    },
    onError: (err) => setMessage({ ok: false, text: (err as Error).message }),
  });

  if (!can("tenants")) return null;
  const roles = isPlatformAdmin ? [...ASSIGNABLE_ROLES, { value: "super_admin", label: "Super admin — platform-wide" }] : ASSIGNABLE_ROLES;

  const submit = () => {
    setMessage(null);
    createUser.mutate({ full_name: fullName.trim(), email: email.trim(), password, roles: [role] });
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Admin users</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="overflow-hidden rounded-xl border border-neutral-200 dark:border-neutral-800">
          <table className="w-full text-sm">
            <thead className="bg-neutral-50 text-left text-xs text-neutral-500 dark:bg-neutral-900">
              <tr>
                <th className="px-3 py-2">Name</th>
                <th className="px-3 py-2">Email</th>
                <th className="px-3 py-2">Role</th>
                <th className="px-3 py-2">Last login</th>
              </tr>
            </thead>
            <tbody>
              {(users.data?.items ?? []).map((u) => (
                <tr key={u.id} className="border-t border-neutral-100 bg-white dark:border-neutral-800 dark:bg-neutral-900">
                  <td className="px-3 py-2">{u.full_name}</td>
                  <td className="px-3 py-2 text-neutral-600 dark:text-neutral-400">{u.email}</td>
                  <td className="px-3 py-2">
                    <div className="flex flex-wrap gap-1">
                      {u.roles.map((r) => <Badge key={r} tone="info">{r.replace("_", " ")}</Badge>)}
                      {u.is_platform_admin ? <Badge tone="success">platform admin</Badge> : null}
                    </div>
                  </td>
                  <td className="px-3 py-2 text-xs text-neutral-500">
                    {u.last_login_at ? new Date(u.last_login_at).toLocaleString() : "—"}
                  </td>
                </tr>
              ))}
              {!users.isLoading && (users.data?.items.length ?? 0) === 0 ? (
                <tr><td colSpan={4} className="px-3 py-3 text-center text-xs text-neutral-500">No other users yet — invite your first admin below.</td></tr>
              ) : null}
            </tbody>
          </table>
          {users.isLoading ? <div className="px-3 py-3 text-xs text-neutral-500">Loading users…</div> : null}
          {users.error ? <div className="px-3 py-3 text-xs text-red-600">{(users.error as Error).message}</div> : null}
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <Input placeholder="Full name" value={fullName} onChange={(e) => setFullName(e.target.value)} />
          <Input type="email" placeholder="Email address" value={email} onChange={(e) => setEmail(e.target.value)} />
          <Input type="password" placeholder="Temporary password (min 8 chars)" value={password} onChange={(e) => setPassword(e.target.value)} />
          <Select value={role} onChange={(e) => setRole(e.target.value)}>
            {roles.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
          </Select>
        </div>
        {message ? (
          <p className={`text-sm ${message.ok ? "text-emerald-600" : "text-red-600"}`}>{message.text}</p>
        ) : null}
        <Button
          disabled={!fullName.trim() || !email.trim() || password.length < 8 || createUser.isPending}
          onClick={submit}
        >
          {createUser.isPending ? "Creating…" : "Add user"}
        </Button>
      </CardContent>
    </Card>
  );
}

const MAX_LOGO_BYTES = 2 * 1024 * 1024;
const ACCEPTED_LOGO_TYPES = "image/png,image/jpeg,image/webp";

function BrandingCard() {
  const can = useAuthStore((s) => s.can);
  const user = useAuthStore((s) => s.user);
  const queryClient = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const tenantId = user?.tenant_id ?? null;
  const canManage = can("tenants") && tenantId !== null;

  const tenant = useQuery<TenantOut, Error>({
    queryKey: ["tenant", tenantId],
    queryFn: () => api.tenant(tenantId as string),
    enabled: canManage,
    staleTime: 60_000,
  });

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["tenant", tenantId] });
  };

  const uploadLogo = useMutation({
    mutationFn: (file: File) => upload<TenantOut>(`/tenants/${tenantId}/logo`, file),
    onSuccess: () => {
      setMessage({ ok: true, text: "Logo updated — it now appears across the dashboard." });
      invalidate();
    },
    onError: (err) => setMessage({ ok: false, text: (err as Error).message }),
  });

  const removeLogo = useMutation({
    mutationFn: () => request<TenantOut>(`/tenants/${tenantId}/logo`, { method: "DELETE" }),
    onSuccess: () => {
      setMessage({ ok: true, text: "Logo removed — the default mark is shown again." });
      invalidate();
    },
    onError: (err) => setMessage({ ok: false, text: (err as Error).message }),
  });

  if (!canManage) return null;

  const onFileSelected = (file: File | undefined) => {
    if (!file) return;
    if (file.size > MAX_LOGO_BYTES) {
      setMessage({ ok: false, text: "Image must be 2 MB or smaller." });
      return;
    }
    if (!ACCEPTED_LOGO_TYPES.split(",").includes(file.type)) {
      setMessage({ ok: false, text: "Use a PNG, JPEG or WEBP image." });
      return;
    }
    setMessage(null);
    uploadLogo.mutate(file);
  };

  const logoUrl = tenant.data?.logo_url ? absoluteUrl(tenant.data.logo_url) : null;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Branding</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex items-center gap-4">
          <BrandLogo src={logoUrl} className="h-14 w-14 shrink-0" />
          <div className="min-w-0 text-sm">
            <p className="font-medium text-neutral-800 dark:text-neutral-200">{tenant.data?.name ?? "…"}</p>
            <p className="text-neutral-500 dark:text-neutral-400">
              Shown in the sidebar and across the workspace.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap gap-2">
          <Button
            variant="secondary"
            disabled={uploadLogo.isPending}
            onClick={() => fileInputRef.current?.click()}
          >
            {uploadLogo.isPending ? "Uploading…" : tenant.data?.logo_url ? "Replace logo" : "Upload logo"}
          </Button>
          {tenant.data?.logo_url ? (
            <Button
              variant="ghost"
              disabled={removeLogo.isPending}
              onClick={() => removeLogo.mutate()}
            >
              Remove
            </Button>
          ) : null}
          <input
            ref={fileInputRef}
            type="file"
            accept={ACCEPTED_LOGO_TYPES}
            className="hidden"
            onChange={(e) => {
              onFileSelected(e.target.files?.[0]);
              e.target.value = "";
            }}
          />
        </div>

        <p className="text-xs text-neutral-500 dark:text-neutral-400">
          PNG, JPEG or WEBP · square works best · max 2 MB.
        </p>

        {message ? (
          <p className={`text-sm ${message.ok ? "text-emerald-600" : "text-red-600"}`}>{message.text}</p>
        ) : null}
      </CardContent>
    </Card>
  );
}

export default function SettingsPage() {
  const router = useRouter();
  const user = useAuthStore((s) => s.user);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const changePassword = async () => {
    try {
      await api.changePassword(current, next);
      setMessage({ ok: true, text: "Password changed. All sessions were revoked — please sign in again." });
      setTimeout(() => router.push("/login"), 1500);
    } catch (err) {
      setMessage({ ok: false, text: (err as Error).message });
    }
  };

  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader title="Settings" description="Account, team and security settings." />
      <div className="space-y-4">
        <Card>
          <CardHeader>
            <CardTitle>Profile</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            <p className="text-neutral-700 dark:text-neutral-300">{user?.email}</p>
            <div className="flex gap-2">
              {user?.roles.map((r) => <Badge key={r} tone="info">{r.replace("_", " ")}</Badge>)}
              {user?.is_platform_admin ? <Badge tone="success">platform admin</Badge> : null}
            </div>
          </CardContent>
        </Card>

        <AdminUsersCard />

        <BrandingCard />

        <Card>
          <CardHeader>
            <CardTitle>Change password</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <Input type="password" placeholder="Current password" value={current} onChange={(e) => setCurrent(e.target.value)} />
            <Input type="password" placeholder="New password (min 8 chars)" value={next} onChange={(e) => setNext(e.target.value)} />
            {message ? (
              <p className={`text-sm ${message.ok ? "text-emerald-600" : "text-red-600"}`}>{message.text}</p>
            ) : null}
            <Button disabled={current.length < 1 || next.length < 8} onClick={() => void changePassword()}>
              Update password
            </Button>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
