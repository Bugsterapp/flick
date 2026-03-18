"use client";

import {
  PostHogIntegrationOAuth,
  LinearIntegrationOAuth,
  SlackIntegrationOAuth,
} from "@/components/IntegrationCards";

export function IntegrationsContent({ project }: { project: { id: string; name: string } }) {
  return (
    <div className="space-y-4">
      <PostHogIntegrationOAuth project={project} />
      <LinearIntegrationOAuth projectId={project.id} />
      <SlackIntegrationOAuth projectId={project.id} />
    </div>
  );
}
