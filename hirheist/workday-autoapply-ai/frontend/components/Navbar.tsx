import Link from "next/link";

const links = [
  { href: "/", label: "Dashboard" },
  { href: "/jobs", label: "Job Search" },
  { href: "/applications", label: "Applications" },
  { href: "/profile", label: "Profile" },
  { href: "/resume", label: "Resume" },
];

export default function Navbar() {
  return (
    <nav className="border-b border-gray-800 bg-gray-900">
      <div className="mx-auto flex max-w-6xl items-center gap-6 px-4 py-3">
        <Link href="/" className="font-bold text-indigo-400">
          Workday AutoApply AI
        </Link>
        <div className="flex gap-4 text-sm">
          {links.map((l) => (
            <Link key={l.href} href={l.href} className="text-gray-300 hover:text-white">
              {l.label}
            </Link>
          ))}
        </div>
      </div>
    </nav>
  );
}
