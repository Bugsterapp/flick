"use client";

import { useProject } from "@/lib/project-context";
import { Suspense } from "react";
import { Loader2 } from "lucide-react";
import { IntegrationsContent } from "./IntegrationsContent";

export default function IntegrationsPage() {
  const project = useProject();

  if (!project) {
    return (
      <div className="max-w-[1400px] mx-auto py-10 px-6 md:px-10 w-full">
        <h1 className="text-xl font-semibold font-sans text-dark-900 tracking-tight">Integrations</h1>
        <p className="mt-4 text-dark-600">No project selected.</p>
      </div>
    );
  }

  return (
    <div className="max-w-[1400px] mx-auto py-10 px-6 md:px-10 w-full space-y-10">
      <div>
        <h1 className="text-xl font-semibold font-sans text-dark-900 tracking-tight">Integrations</h1>
        <p className="text-sm text-dark-600 mt-1">Manage external connections for {project.name}</p>
      </div>

      <Suspense
        fallback={
          <div className="flex items-center justify-center py-12">
            <Loader2 className="h-8 w-8 animate-spin text-dark-600/40" />
          </div>
        }
      >
        <IntegrationsContent project={project} />
      </Suspense>
    </div>
  );
}
