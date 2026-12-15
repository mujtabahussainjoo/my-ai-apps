"use client";

import { useCallback, useEffect, useState } from "react";
import { applyToPending, deleteApplication, listApplications } from "@/services/api";
import type { Application } from "@/services/types";

const statusColors: Record<string, string> = {
  pending: "text-yellow-400",
  submitted: "text-emerald-400",
  failed: "text-red-400",
  withdrawn: "text-gray-400",
};

export default function ApplicationsPage() {
  const [apps, setApps] = useState<Application[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    try {
      setApps(await listApplications());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function handleApply() {
    setError("");
    setBusy(true);
    try {
      await applyToPending({ auto_submit: true, generate_cover_letters: true });
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Applications</h1>
        <button
          onClick={handleApply}
          disabled={busy}
          className="rounded bg-indigo-600 px-4 py-2 text-sm font-medium hover:bg-indigo-500 disabled:opacity-50"
        >
          Run Auto-Apply
        </button>
      </div>
      {error && <p className="text-sm text-red-400">{error}</p>}
      <div className="space-y-3">
        {apps.map((app) => (
          <div key={app.id} className="rounded border border-gray-800 bg-gray-900 p-4">
            <div className="flex items-start justify-between gap-4">
              <div>
                <p className="font-semibold">{app.job_title}</p>
                <p className="text-sm text-gray-400">
                  {app.company} {app.location ? `· ${app.location}` : ""}
                </p>
                {app.error_message && (
                  <p className="mt-1 text-xs text-red-400">{app.error_message}</p>
                )}
              </div>
              <div className="flex items-center gap-3">
                <span className={`text-xs font-semibold ${statusColors[app.status] ?? ""}`}>
                  {app.status.toUpperCase()}
                </span>
                <button
                  onClick={async () => {
                    await deleteApplication(app.id);
                    await refresh();
                  }}
                  className="text-xs text-gray-500 hover:text-red-400"
                >
                  Delete
                </button>
              </div>
            </div>
          </div>
        ))}
        {apps.length === 0 && <p className="text-sm text-gray-500">No applications yet.</p>}
      </div>
    </div>
  );
}
