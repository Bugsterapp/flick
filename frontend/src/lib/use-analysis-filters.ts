"use client";

import { useCallback, useSyncExternalStore } from "react";

export interface PersonPropertyFilter {
  key: string;
  value: string;
}

export interface AnalysisFilters {
  person_distinct_id?: string;
  visited_url?: string;
  min_duration_seconds?: number;
  has_console_errors?: boolean;
  person_property_filters?: PersonPropertyFilter[];
}

const STORAGE_PREFIX = "flick-analysis-filters-";
const listeners = new Set<() => void>();

function subscribe(cb: () => void) {
  listeners.add(cb);
  return () => listeners.delete(cb);
}

function notify() {
  listeners.forEach((cb) => cb());
}

function getKey(projectId: string) {
  return `${STORAGE_PREFIX}${projectId}`;
}

function readFilters(projectId: string): AnalysisFilters {
  if (typeof window === "undefined") return {};
  try {
    const raw = localStorage.getItem(getKey(projectId));
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

export function useAnalysisFilters(projectId: string | undefined) {
  const filters = useSyncExternalStore(
    subscribe,
    () => (projectId ? JSON.stringify(readFilters(projectId)) : "{}"),
    () => "{}",
  );

  const parsed: AnalysisFilters = JSON.parse(filters);

  const setFilters = useCallback(
    (next: AnalysisFilters) => {
      if (!projectId) return;
      const clean: Record<string, unknown> = {};
      for (const [k, v] of Object.entries(next)) {
        if (v != null && v !== "" && v !== false && v !== 0) clean[k] = v;
      }
      if (Object.keys(clean).length === 0) {
        localStorage.removeItem(getKey(projectId));
      } else {
        localStorage.setItem(getKey(projectId), JSON.stringify(clean));
      }
      notify();
    },
    [projectId],
  );

  const hasActiveFilters = Object.values(parsed).some(
    (v) => v != null && v !== "" && v !== false && v !== 0,
  );

  return { filters: parsed, setFilters, hasActiveFilters } as const;
}
