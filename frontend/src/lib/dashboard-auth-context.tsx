"use client";

import { createContext, useContext } from "react";

type DashboardAuthContextValue = {
  isAdmin: boolean;
};

export const DashboardAuthContext = createContext<DashboardAuthContextValue>({ isAdmin: false });

export function useDashboardAuth() {
  return useContext(DashboardAuthContext);
}
