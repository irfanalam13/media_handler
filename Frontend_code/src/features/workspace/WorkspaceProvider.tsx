"use client";

import { createContext, useContext } from "react";
import type { ReactNode } from "react";
import { useWorkspaceModel } from "@/features/workspace/hooks/useWorkspaceModel";

type WorkspaceModel = ReturnType<typeof useWorkspaceModel>;
const WorkspaceContext = createContext<WorkspaceModel | null>(null);

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const workspace = useWorkspaceModel();
  return <WorkspaceContext.Provider value={workspace}>{children}</WorkspaceContext.Provider>;
}

export function useWorkspace() {
  const workspace = useContext(WorkspaceContext);
  if (!workspace) throw new Error("useWorkspace must be used inside WorkspaceProvider.");
  return workspace;
}
