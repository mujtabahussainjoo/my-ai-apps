import Link from "next/link";

export default function Home() {
  const stats = [
    { label: "Job Search", desc: "Search Workday career sites for openings", href: "/jobs" },
    { label: "Applications", desc: "Track and submit pending applications", href: "/applications" },
    { label: "Profile", desc: "Manage your candidate details", href: "/profile" },
    { label: "Resume", desc: "Upload and parse your resume", href: "/resume" },
  ];

  return (
    <div className="space-y-8">
      <header className="space-y-3">
        <h1 className="text-3xl font-bold">Dashboard</h1>
        <p className="text-gray-400">
          Automate your Workday job applications with AI-powered matching, cover letter
          generation, and browser automation.
        </p>
      </header>
      <div className="grid gap-4 sm:grid-cols-2">
        {stats.map((s) => (
          <Link
            key={s.href}
            href={s.href}
            className="rounded-lg border border-gray-800 bg-gray-900 p-6 transition hover:border-indigo-500"
          >
            <h2 className="text-lg font-semibold text-indigo-400">{s.label}</h2>
            <p className="mt-1 text-sm text-gray-400">{s.desc}</p>
          </Link>
        ))}
      </div>
    </div>
  );
}
