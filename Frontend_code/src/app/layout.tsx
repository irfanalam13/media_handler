import "./globals.css";
import type { Metadata } from "next";

export const metadata:Metadata={title:"Social Media Handler",description:"Single-owner social media management"};
export default function RootLayout({children}:{children:React.ReactNode}){return <html lang="en"><body>{children}</body></html>}
