"use client";

import { useState } from "react";
import { applyDirect, getApplication, searchAndApply, searchJobs } from "@/services/api";
import type { Application, JobListing } from "@/services/types";

export default function JobSearchPage() {
  const [keywords, setKeywords] = useState("");
  const [company, setCompany] = useState("");
  const [location, setLocation] = useState("");
  const [results, setResults] = useState<JobListing[]>([]);
  const [applications, setApplications] = useState<Application[]>([]);
  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");

  async function pollApplication(id: number): Promise<Application> {
    // The automation runs server-side; poll until it finishes (max ~4 min).
    for (let i = 0; i < 30; i++) {
      const app = await getApplication(id);
      if (app.status !== "pending") return app;
      await new Promise((r) => setTimeout(r, 8000));
    }
    return getApplication(id);
  }

  async function handleAutoApply(job: JobListing) {
    setError("");
    setStatus("Automation started — filling the Workday form…");
    setApplying(job.url);
    try {
      const queued = await applyDirect({ job_url: job.url });
      setApplications((prev) => [queued, ...prev]);
      const app = await pollApplication(queued.id);
      setApplications((prev) => prev.map((a) => (a.id === app.id ? app : a)));
      if (app.status === "submitted") {
        setStatus(`Submitted "${app.job_title}" at ${app.company}`);
      } else {
        setStatus(
          `Auto-apply couldn't finish "${app.job_title}" — ${app.error_message || "check the Applications page for details"}`
        );
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setStatus("");
    } finally {
      setApplying(null);
    }
  }

  async function handleSearch() {
    setError("");
    setLoading(true);
    try {
      setResults(
        await searchJobs({ keywords, company, location: location || undefined, max_results: 20 })
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }

  async function handleApply() {
    setError("");
    setLoading(true);
    try {
      setApplications(
        await searchAndApply({
          keywords,
          company,
          location: location || undefined,
          max_results: 5,
        })
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }

  const inputClass =
    "w-full rounded border border-gray-700 bg-gray-900 px-3 py-2 text-sm outline-none focus:border-indigo-500";

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">Job Search</h1>
      <div className="grid gap-3 sm:grid-cols-3">
        <input
          className={inputClass}
          placeholder="Keywords, or paste a full Workday job URL"
          value={keywords}
          onChange={(e) => setKeywords(e.target.value)}
        />
        <input
          className={inputClass}
          placeholder="Company (tenant slug like workday, or full careers URL)"
          value={company}
          onChange={(e) => setCompany(e.target.value)}
        />
        <input
          className={inputClass}
          placeholder="Location (optional)"
          value={location}
          onChange={(e) => setLocation(e.target.value)}
        />
      </div>
      <div className="flex gap-3">
        <button
          onClick={handleSearch}
          disabled={loading || !keywords || !company}
          className="rounded bg-indigo-600 px-4 py-2 text-sm font-medium hover:bg-indigo-500 disabled:opacity-50"
        >
          Search Jobs
        </button>
        <button
          onClick={handleApply}
          disabled={loading || !keywords || !company}
          className="rounded bg-emerald-600 px-4 py-2 text-sm font-medium hover:bg-emerald-500 disabled:opacity-50"
        >
          Search &amp; Queue Applications
        </button>
      </div>
      {error && <p className="text-sm text-red-400">{error}</p>}
      {status && <p className="text-sm text-emerald-400">{status}</p>}

      {applications.length > 0 && (
        <p className="text-sm text-gray-400">
          Queued {applications.length} applications. Track them under Applications.
        </p>
      )}

      <div className="space-y-3">
        {results.map((job) => (
          <div key={job.url} className="rounded border border-gray-800 bg-gray-900 p-4">
            <div className="flex items-start justify-between gap-4">
              <div>
                <a
                  href={job.url}
                  target="_blank"
                  rel="noreferrer"
                  className="font-semibold text-indigo-400 hover:underline"
                >
                  {job.title}
                </a>
                <p className="text-sm text-gray-400">
                  {job.company} {job.location ? `· ${job.location}` : ""}{" "}
                  {job.posted_date ? `· ${job.posted_date}` : ""}
                </p>
              </div>
              <button
                onClick={() => handleAutoApply(job)}
                disabled={applying !== null}
                className="whitespace-nowrap rounded bg-emerald-600 px-3 py-1.5 text-xs font-medium hover:bg-emerald-500 disabled:opacity-50"
              >
                {applying === job.url ? "Applying…" : "Auto-Apply"}
              </button>
            </div>
          </div>
        ))}
        {loading && <p className="text-sm text-gray-400">Working…</p>}
      </div>
    </div>
  );
}
