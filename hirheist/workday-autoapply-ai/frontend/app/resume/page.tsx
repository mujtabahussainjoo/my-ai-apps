"use client";

import { useCallback, useEffect, useState } from "react";
import { deleteResume, listResumes, uploadResume } from "@/services/api";
import type { Resume } from "@/services/types";

export default function ResumePage() {
  const [resumes, setResumes] = useState<Resume[]>([]);
  const [message, setMessage] = useState("");

  const refresh = useCallback(async () => {
    try {
      setResumes(await listResumes());
    } catch (e) {
      setMessage(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function handleUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setMessage("");
    try {
      await uploadResume(file);
      await refresh();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">Resume</h1>
      <label className="inline-block cursor-pointer rounded bg-indigo-600 px-4 py-2 text-sm font-medium hover:bg-indigo-500">
        Upload Resume (PDF, DOCX, TXT)
        <input type="file" accept=".pdf,.docx,.txt" onChange={handleUpload} className="hidden" />
      </label>
      {message && <p className="text-sm text-red-400">{message}</p>}
      <div className="space-y-3">
        {resumes.map((r) => (
          <div
            key={r.id}
            className="flex items-center justify-between rounded border border-gray-800 bg-gray-900 p-4"
          >
            <div>
              <p className="font-medium">{r.filename}</p>
              <p className="text-xs text-gray-400">
                {r.skills.join(", ") || "No skills detected"}
                {r.years_experience ? ` · ${r.years_experience} yrs experience` : ""}
              </p>
            </div>
            <button
              onClick={async () => {
                await deleteResume(r.id);
                await refresh();
              }}
              className="text-xs text-gray-500 hover:text-red-400"
            >
              Delete
            </button>
          </div>
        ))}
        {resumes.length === 0 && <p className="text-sm text-gray-500">No resumes uploaded yet.</p>}
      </div>
    </div>
  );
}
