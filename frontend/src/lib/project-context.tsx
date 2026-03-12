"use client";

import { createContext, useContext } from "react";

export const ProjectContext = createContext<any>(null);

export function useProject() {
  return useContext(ProjectContext);
}
