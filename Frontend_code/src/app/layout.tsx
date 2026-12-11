import "./globals.css";
import type { Metadata } from "next";

export const metadata:Metadata={title:"Social Media Handler | Social Command Center",description:"Plan social content, manage conversations, and track account insights in one workspace."};
export default function RootLayout({children}:{children:React.ReactNode}){return <html lang="en"><body>{children}</body></html>}
