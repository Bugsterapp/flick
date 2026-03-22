export type DetectionMode = "unified" | "event_centric" | "agentic";

export interface WatcherFilters {
  person_distinct_id?: string;
  visited_url?: string;
  min_duration_seconds?: number;
  has_console_errors?: boolean;
}

export interface Watcher {
  id: string;
  name: string;
  description: string;
  prompt: string;
  detectionMode: DetectionMode;
  filters: WatcherFilters;
  customEvent?: string;
  maxSessionsPerRun: number;
  maxSessionsPerMonth: number;
  sessionsUsedThisMonth: number;
  isActive: boolean;
  isScheduled: boolean;
  createdAt: string;
  updatedAt: string;
  lastRunAt: string | null;
  lastRunIssuesFound: number;
}

export interface WatcherRun {
  id: string;
  watcherId: string;
  status: "completed" | "running" | "failed";
  sessionsTotal: number;
  sessionsProcessed: number;
  issuesFound: number;
  startedAt: string;
  completedAt: string | null;
}

export const DUMMY_WATCHERS: Watcher[] = [
  {
    id: "w-1",
    name: "Onboarding Sentinel",
    description: "Monitors the onboarding flow for new users, catching drop-offs and broken steps.",
    prompt: "Focus on the onboarding wizard. Look for users getting stuck on any step, forms that fail to submit, loading states that never resolve, and any UI that shows 'undefined' or error states. Pay special attention to the account setup and first-project-creation flows.",
    detectionMode: "unified",
    filters: { visited_url: "/onboarding", min_duration_seconds: 10 },
    maxSessionsPerRun: 25,
    maxSessionsPerMonth: 500,
    sessionsUsedThisMonth: 312,
    isActive: true,
    isScheduled: true,
    createdAt: "2026-03-10T14:00:00Z",
    updatedAt: "2026-03-19T09:30:00Z",
    lastRunAt: "2026-03-21T06:00:00Z",
    lastRunIssuesFound: 3,
  },
  {
    id: "w-2",
    name: "Payment Verifier",
    description: "Checks that users who pay actually receive their credits and plan upgrades.",
    prompt: "After a payment event, verify that the user's plan type updates correctly (free→pro, pro→business) and that credit balance reflects the purchased amount. Flag any session where the user paid but still sees 'Free' plan or incorrect credits.",
    detectionMode: "event_centric",
    filters: {},
    customEvent: "paid_onboarding",
    maxSessionsPerRun: 15,
    maxSessionsPerMonth: 200,
    sessionsUsedThisMonth: 47,
    isActive: true,
    isScheduled: true,
    createdAt: "2026-03-12T10:00:00Z",
    updatedAt: "2026-03-20T15:45:00Z",
    lastRunAt: "2026-03-21T06:00:00Z",
    lastRunIssuesFound: 1,
  },
  {
    id: "w-3",
    name: "P1 Users Monitor",
    description: "Dedicated watcher for priority-1 users to catch any friction immediately.",
    prompt: "These are our highest-value users. Look for any errors, slow loads, broken interactions, or confusing UI states. Even minor issues matter for this segment. Check API failures, rage clicks, and any moment where the user appears confused or blocked.",
    detectionMode: "unified",
    filters: { person_distinct_id: "p1-cohort" },
    maxSessionsPerRun: 50,
    maxSessionsPerMonth: 1000,
    sessionsUsedThisMonth: 720,
    isActive: true,
    isScheduled: true,
    createdAt: "2026-03-08T11:00:00Z",
    updatedAt: "2026-03-21T06:15:00Z",
    lastRunAt: "2026-03-21T06:15:00Z",
    lastRunIssuesFound: 5,
  },
  {
    id: "w-4",
    name: "Agent Creation Flow",
    description: "Watches the text and voice agent creation funnels for completion issues.",
    prompt: "Monitor users going through the agent creation flow. Check both text-agent and voice-agent creation paths. Look for form validation errors, API failures during agent saving, and any state where the user completes the form but the agent doesn't appear in their list.",
    detectionMode: "agentic",
    filters: { visited_url: "/agents/create" },
    maxSessionsPerRun: 20,
    maxSessionsPerMonth: 300,
    sessionsUsedThisMonth: 0,
    isActive: false,
    isScheduled: false,
    createdAt: "2026-03-15T16:00:00Z",
    updatedAt: "2026-03-15T16:00:00Z",
    lastRunAt: null,
    lastRunIssuesFound: 0,
  },
  {
    id: "w-5",
    name: "Voice Agent Tester",
    description: "Focuses on voice agent testing sessions to detect audio and connection bugs.",
    prompt: "Look for issues in the voice agent testing experience. Check for WebRTC connection failures, audio not playing, microphone permission errors, and any UI that shows the call as connected but no audio is flowing. Also watch for the test-call modal getting stuck.",
    detectionMode: "unified",
    filters: { visited_url: "/agents/test", min_duration_seconds: 30 },
    maxSessionsPerRun: 10,
    maxSessionsPerMonth: 150,
    sessionsUsedThisMonth: 88,
    isActive: true,
    isScheduled: false,
    createdAt: "2026-03-18T09:00:00Z",
    updatedAt: "2026-03-20T11:00:00Z",
    lastRunAt: "2026-03-20T11:00:00Z",
    lastRunIssuesFound: 2,
  },
];

export const DUMMY_RUNS: WatcherRun[] = [
  {
    id: "r-1",
    watcherId: "w-1",
    status: "completed",
    sessionsTotal: 25,
    sessionsProcessed: 25,
    issuesFound: 3,
    startedAt: "2026-03-21T06:00:00Z",
    completedAt: "2026-03-21T06:12:00Z",
  },
  {
    id: "r-2",
    watcherId: "w-1",
    status: "completed",
    sessionsTotal: 25,
    sessionsProcessed: 25,
    issuesFound: 1,
    startedAt: "2026-03-20T06:00:00Z",
    completedAt: "2026-03-20T06:10:00Z",
  },
  {
    id: "r-3",
    watcherId: "w-1",
    status: "completed",
    sessionsTotal: 25,
    sessionsProcessed: 25,
    issuesFound: 0,
    startedAt: "2026-03-19T06:00:00Z",
    completedAt: "2026-03-19T06:11:00Z",
  },
  {
    id: "r-4",
    watcherId: "w-2",
    status: "completed",
    sessionsTotal: 15,
    sessionsProcessed: 15,
    issuesFound: 1,
    startedAt: "2026-03-21T06:00:00Z",
    completedAt: "2026-03-21T06:08:00Z",
  },
  {
    id: "r-5",
    watcherId: "w-2",
    status: "completed",
    sessionsTotal: 15,
    sessionsProcessed: 15,
    issuesFound: 0,
    startedAt: "2026-03-20T06:00:00Z",
    completedAt: "2026-03-20T06:07:00Z",
  },
  {
    id: "r-6",
    watcherId: "w-3",
    status: "completed",
    sessionsTotal: 50,
    sessionsProcessed: 50,
    issuesFound: 5,
    startedAt: "2026-03-21T06:00:00Z",
    completedAt: "2026-03-21T06:25:00Z",
  },
  {
    id: "r-7",
    watcherId: "w-3",
    status: "failed",
    sessionsTotal: 50,
    sessionsProcessed: 32,
    issuesFound: 2,
    startedAt: "2026-03-20T06:00:00Z",
    completedAt: "2026-03-20T06:18:00Z",
  },
  {
    id: "r-8",
    watcherId: "w-5",
    status: "completed",
    sessionsTotal: 10,
    sessionsProcessed: 10,
    issuesFound: 2,
    startedAt: "2026-03-20T11:00:00Z",
    completedAt: "2026-03-20T11:06:00Z",
  },
  {
    id: "r-9",
    watcherId: "w-3",
    status: "completed",
    sessionsTotal: 50,
    sessionsProcessed: 50,
    issuesFound: 3,
    startedAt: "2026-03-19T06:00:00Z",
    completedAt: "2026-03-19T06:22:00Z",
  },
  {
    id: "r-10",
    watcherId: "w-5",
    status: "completed",
    sessionsTotal: 10,
    sessionsProcessed: 10,
    issuesFound: 0,
    startedAt: "2026-03-19T14:00:00Z",
    completedAt: "2026-03-19T14:05:00Z",
  },
];

const MODE_LABELS: Record<DetectionMode, string> = {
  unified: "Unified",
  event_centric: "Event-Centric",
  agentic: "Agentic",
};

export function detectionModeLabel(mode: DetectionMode): string {
  return MODE_LABELS[mode] ?? mode;
}

export function relativeTime(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diff / 60_000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return `${days}d ago`;
}

export function formatDuration(startIso: string, endIso: string): string {
  const diff = new Date(endIso).getTime() - new Date(startIso).getTime();
  const secs = Math.floor(diff / 1000);
  if (secs < 60) return `${secs}s`;
  const mins = Math.floor(secs / 60);
  const remSecs = secs % 60;
  return `${mins}m ${remSecs}s`;
}
