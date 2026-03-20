import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatDate(date: string) {
  const d = new Date(date);
  const now = new Date();
  const sameYear = d.getFullYear() === now.getFullYear();

  const options: Intl.DateTimeFormatOptions = {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  };
  if (!sameYear) {
    options.year = "numeric";
  }

  return d.toLocaleString(undefined, options);
}

export function formatDuration(seconds: number) {
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${m}m ${s}s`;
}

export function formatReplayTimestamp(ms: number) {
  const totalSecs = Math.floor(ms / 1000);
  const m = Math.floor(totalSecs / 60);
  const s = totalSecs % 60;
  return `${m}m ${s}s`;
}

/**
 * Opens the session in the full PostHog app (full-quality replay when logged in).
 * Same path as backend PostHogClient.get_direct_replay_url.
 */
export function posthogReplayAppUrl(
  posthogHost: string | null | undefined,
  posthogProjectId: string | null | undefined,
  sessionId: string | null | undefined,
  seekToSeconds?: number | null,
): string | null {
  if (!posthogHost?.trim() || !posthogProjectId?.trim() || !sessionId?.trim()) return null;
  const host = posthogHost.replace(/\/$/, "");
  let url = `${host}/project/${posthogProjectId}/replay/${encodeURIComponent(sessionId.trim())}`;
  if (seekToSeconds != null && Number.isFinite(seekToSeconds) && seekToSeconds >= 0) {
    url += `?t=${Math.floor(seekToSeconds)}`;
  }
  return url;
}

/**
 * Prefer the authenticated PostHog replay URL; fall back to a non-embed replay_url; last resort embed URL.
 */
export function resolvePosthogOpenReplayUrl(opts: {
  replayUrl?: string | null;
  posthogHost?: string | null;
  posthogProjectId?: string | null;
  sessionId?: string | null;
  seekToSeconds?: number | null;
}): string | null {
  const { replayUrl, posthogHost, posthogProjectId, sessionId, seekToSeconds } = opts;
  const app = posthogReplayAppUrl(posthogHost, posthogProjectId, sessionId, seekToSeconds);
  if (app) return app;
  const embed = replayUrl?.includes("/embedded/");
  if (replayUrl && !embed) {
    const base = replayUrl.split("?")[0];
    if (seekToSeconds != null && Number.isFinite(seekToSeconds) && seekToSeconds >= 0) {
      return `${base}?t=${Math.floor(seekToSeconds)}`;
    }
    return replayUrl;
  }
  return replayUrl ?? null;
}
