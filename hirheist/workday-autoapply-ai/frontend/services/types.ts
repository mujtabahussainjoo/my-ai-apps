export interface Profile {
  id: number;
  full_name: string;
  email: string;
  phone: string | null;
  location: string | null;
  linkedin_url: string | null;
  years_of_experience: number | null;
  skills: string[];
  work_authorization: string | null;
  desired_salary: string | null;
  summary: string | null;
  created_at: string;
}

export interface Resume {
  id: number;
  filename: string;
  content_type: string;
  skills: string[];
  years_experience: number | null;
  created_at: string;
}

export interface JobListing {
  title: string;
  company: string;
  location: string | null;
  url: string;
  description: string | null;
  posted_date: string | null;
}

export interface Application {
  id: number;
  profile_id: number | null;
  resume_id: number | null;
  job_title: string;
  company: string;
  job_url: string;
  location: string | null;
  match_score: number | null;
  status: "pending" | "submitted" | "failed" | "withdrawn";
  cover_letter: string | null;
  error_message: string | null;
  submitted_at: string | null;
  created_at: string;
}
