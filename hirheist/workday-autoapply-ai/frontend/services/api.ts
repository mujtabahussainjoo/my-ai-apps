import type { Application, JobListing, Profile, Resume } from "./types";

// Call the backend directly from the browser: Next's rewrite proxy has a 30s
// socket timeout that breaks long-running Workday searches.
const BASE =
  (typeof process !== "undefined" && process.env.NEXT_PUBLIC_API_URL) ||
  "http://localhost:8000/api/v1";

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed: ${res.status}`);
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

// Profiles
export const listProfiles = () => request<Profile[]>("/profiles");
export const createProfile = (data: Partial<Profile>) =>
  request<Profile>("/profiles", { method: "POST", body: JSON.stringify(data) });
export const updateProfile = (id: number, data: Partial<Profile>) =>
  request<Profile>(`/profiles/${id}`, { method: "PUT", body: JSON.stringify(data) });
export const deleteProfile = (id: number) => request<void>(`/profiles/${id}`, { method: "DELETE" });

// Resumes
export const listResumes = () => request<Resume[]>("/resumes");
export const uploadResume = async (file: File): Promise<Resume> => {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${BASE}/resumes`, { method: "POST", body: form });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `Upload failed: ${res.status}`);
  }
  return res.json();
};
export const deleteResume = (id: number) => request<void>(`/resumes/${id}`, { method: "DELETE" });

// Jobs
export const searchJobs = (data: {
  keywords: string;
  location?: string;
  company: string;
  max_results?: number;
}) => request<JobListing[]>("/jobs/search", { method: "POST", body: JSON.stringify(data) });

export const searchAndApply = (params: {
  keywords: string;
  location?: string;
  company: string;
  max_results?: number;
}) =>
  request<Application[]>(
    `/applications/run-search-and-apply?keywords=${encodeURIComponent(params.keywords)}` +
      `&company=${encodeURIComponent(params.company)}` +
      (params.location ? `&location=${encodeURIComponent(params.location)}` : "") +
      `&max_results=${params.max_results ?? 5}`,
    { method: "POST" }
  );

// Applications
export const listApplications = (status?: string) =>
  request<Application[]>(status ? `/applications?status=${status}` : "/applications");
export const applyDirect = (data: { job_url: string; auto_submit?: boolean }) =>
  request<Application>("/applications/apply-direct", { method: "POST", body: JSON.stringify(data) });
export const getApplication = (id: number) => request<Application>(`/applications/${id}`);
export const applyToPending = (data: {
  application_ids?: number[];
  auto_submit: boolean;
  generate_cover_letters: boolean;
}) =>
  request<Application[]>("/applications/apply", { method: "POST", body: JSON.stringify(data) });
export const deleteApplication = (id: number) =>
  request<void>(`/applications/${id}`, { method: "DELETE" });
