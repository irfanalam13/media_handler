import type {ReactNode} from "react";
import {WorkspaceProvider} from "@/features/workspace/WorkspaceProvider";
import WorkspaceFrame from "@/features/workspace/WorkspaceFrame";

export default function WorkspaceLayout({children}:{children:ReactNode}){
 return <WorkspaceProvider><WorkspaceFrame>{children}</WorkspaceFrame></WorkspaceProvider>;
}
