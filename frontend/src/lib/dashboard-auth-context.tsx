"use client";

import { createContext, useContext } from "react";

type DashboardAuthContextValue = {
  isAdmin: boolean;
  canManageProject: boolean;
};

export const DashboardAuthContext = createContext<DashboardAuthContextValue>({
  isAdmin: false,
  canManageProject: false,
});

export function useDashboardAuth() {
  return useContext(DashboardAuthContext);
}
