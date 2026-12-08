import { redirect } from "next/navigation";

export default function RootPage() {
  // The status page was Phase 1; the product entry point is the dashboard.
  redirect("/overview");
}
