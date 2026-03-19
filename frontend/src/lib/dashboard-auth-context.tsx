"use client";

import { createContext, useContext } from "react";

type DashboardAuthContextValue = {
  isAdmin: boolean;
  isAuthenticated: boolean;
};

export const DashboardAuthContext = createContext<DashboardAuthContextValue>({
  isAdmin: false,
  isAuthenticated: false,
});

export function useDashboardAuth() {
  return useContext(DashboardAuthContext);
}
