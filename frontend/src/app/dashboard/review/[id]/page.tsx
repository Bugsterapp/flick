"use client";

import { Suspense } from "react";
import { Loader2 } from "lucide-react";
import { useDashboardAuth } from "@/lib/dashboard-auth-context";
import { IssueDetailSimplifiedInner } from "../../issues/IssueDetailSimplified";

export default function PendingIssueDetailPage() {
  const { isAdmin } = useDashboardAuth();
  if (!isAdmin) return null;

  return (
    <Suspense
      fallback={
        <div className="h-screen flex items-center justify-center bg-vanilla-100">
          <Loader2 className="h-8 w-8 animate-spin text-dark-600/30" />
        </div>
      }
    >
      <IssueDetailSimplifiedInner />
    </Suspense>
  );
}
