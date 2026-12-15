"use client";

import { useEffect, useState } from "react";
import { createProfile, listProfiles, listResumes, updateProfile } from "@/services/api";
import type { Profile, Resume } from "@/services/types";

interface ExpEntry {
  title: string | null;
  company: string | null;
  startDate: string | null;
  endDate: string | null;
}

export default function ProfilePage() {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [experience, setExperience] = useState<ExpEntry[]>([]);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");

  const empty = {
    full_name: "",
    email: "",
    phone: "",
    location: "",
    linkedin_url: "",
    years_of_experience: "",
    skills: "",
    work_authorization: "",
    desired_salary: "",
    summary: "",
  };
  const [form, setForm] = useState({ ...empty });

  useEffect(() => {
    listResumes()
      .then((resumes: Resume[]) => {
        if (resumes.length) setExperience((resumes[0] as Resume & { experience?: ExpEntry[] }).experience || []);
      })
      .catch(() => {});
    listProfiles().then((profiles) => {
      if (profiles.length) {
        setProfile(profiles[0]);
        setForm({
          full_name: profiles[0].full_name,
          email: profiles[0].email,
          phone: profiles[0].phone ?? "",
          location: profiles[0].location ?? "",
          linkedin_url: profiles[0].linkedin_url ?? "",
          years_of_experience: profiles[0].years_of_experience?.toString() ?? "",
          skills: profiles[0].skills.join(", "),
          work_authorization: profiles[0].work_authorization ?? "",
          desired_salary: profiles[0].desired_salary ?? "",
          summary: profiles[0].summary ?? "",
        });
      }
    });
  }, []);

  function set(field: keyof typeof empty, value: string) {
    setForm((f) => ({ ...f, [field]: value }));
  }

  async function handleSave() {
    setSaving(true);
    setMessage("");
    const payload = {
      full_name: form.full_name,
      email: form.email,
      phone: form.phone || null,
      location: form.location || null,
      linkedin_url: form.linkedin_url || null,
      years_of_experience: form.years_of_experience ? Number(form.years_of_experience) : null,
      skills: form.skills.split(",").map((s) => s.trim()).filter(Boolean),
      work_authorization: form.work_authorization || null,
      desired_salary: form.desired_salary || null,
      summary: form.summary || null,
    };
    try {
      if (profile) {
        setProfile(await updateProfile(profile.id, payload));
      } else {
        setProfile(await createProfile(payload));
      }
      setMessage("Saved!");
    } catch (e) {
      setMessage(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  }

  const inputClass =
    "w-full rounded border border-gray-700 bg-gray-900 px-3 py-2 text-sm outline-none focus:border-indigo-500";
  const fields: [keyof typeof empty, string][] = [
    ["full_name", "Full Name"],
    ["email", "Email"],
    ["phone", "Phone"],
    ["location", "Location"],
    ["linkedin_url", "LinkedIn URL"],
    ["years_of_experience", "Years of Experience"],
    ["skills", "Skills (comma-separated)"],
    ["work_authorization", "Work Authorization"],
    ["desired_salary", "Desired Salary"],
  ];

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">Profile</h1>

      {experience.length > 0 && (
        <section className="rounded-lg border border-gray-800 bg-gray-900 p-5">
          <h2 className="text-lg font-semibold text-indigo-400">
            Work Experience ({experience.length} companies)
          </h2>
          <p className="mt-1 text-xs text-gray-400">
            Imported from your uploaded resume. The extension uses this to fill
            &ldquo;My Experience&rdquo; sections on job forms.
          </p>
          <ul className="mt-4 space-y-3">
            {experience.map((e, i) => (
              <li key={i} className="rounded border border-gray-800 p-3">
                <p className="font-medium">{e.title || "—"}</p>
                <p className="text-sm text-gray-400">
                  {e.company || "—"}
                  {e.startDate ? ` · ${e.startDate} → ${e.endDate || "Present"}` : ""}
                </p>
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="grid gap-4 sm:grid-cols-2">
        {fields.map(([key, label]) => (
          <label key={key} className="block">
            <span className="mb-1 block text-xs text-gray-400">{label}</span>
            <input
              className={inputClass}
              value={form[key]}
              onChange={(e) => set(key, e.target.value)}
            />
          </label>
        ))}
        <label className="block sm:col-span-2">
          <span className="mb-1 block text-xs text-gray-400">Summary</span>
          <textarea
            className={`${inputClass} h-32`}
            value={form.summary}
            onChange={(e) => set("summary", e.target.value)}
          />
        </label>
      </div>
      <div className="flex items-center gap-3">
        <button
          onClick={handleSave}
          disabled={saving || !form.full_name || !form.email}
          className="rounded bg-indigo-600 px-4 py-2 text-sm font-medium hover:bg-indigo-500 disabled:opacity-50"
        >
          {saving ? "Saving…" : "Save Profile"}
        </button>
        {message && <span className="text-sm text-gray-400">{message}</span>}
      </div>
    </div>
  );
}
