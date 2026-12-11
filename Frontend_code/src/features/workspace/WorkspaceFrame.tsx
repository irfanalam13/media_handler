"use client";

import Link from "next/link";
import {usePathname,useRouter} from "next/navigation";
import {useEffect} from "react";
import type {ReactNode} from "react";
import {useWorkspace} from "@/features/workspace/WorkspaceProvider";

const navigation=[
 {href:"/dashboard",label:"Overview",icon:"overview"},
 {href:"/create",label:"Create",icon:"create"},
 {href:"/agent",label:"AI assistant",icon:"assistant"},
 {href:"/accounts",label:"Accounts",icon:"accounts"},
 {href:"/posts",label:"Posts",icon:"posts"},
 {href:"/comments",label:"Comments",icon:"comments"},
 {href:"/analytics",label:"Analytics",icon:"analytics"},
 {href:"/inbox",label:"Inbox",icon:"inbox"},
];

type NavigationIconName=typeof navigation[number]["icon"];

function NavigationIcon({name}:{name:NavigationIconName}){
 const paths:Record<NavigationIconName,string>={
  overview:"M3.5 3.5h7v7h-7zM13.5 3.5h7v4h-7zM13.5 10.5h7v10h-7zM3.5 13.5h7v7h-7z",
  create:"M12 5v14M5 12h14",
  assistant:"M12 3.5 13.9 9l5.6 1.9-5.6 1.9-1.9 5.7-1.9-5.7-5.6-1.9L10.1 9zM19 3v4M17 5h4",
  accounts:"M16 20v-1.5a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4V20M9.5 10.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7ZM17 4a3.5 3.5 0 0 1 0 6.8M21 20v-1.5a4 4 0 0 0-3-3.9",
  posts:"M6 3.5h8l4 4V20a.5.5 0 0 1-.5.5h-11A.5.5 0 0 1 6 20zM14 3.5v4h4M9 12h6M9 16h6",
  comments:"M4 5.5h16v11H9l-5 3zM8 10h8M8 13h5",
  analytics:"M4 20V11M10 20V4M16 20v-7M22 20H2",
  inbox:"M4 5h16l2 11h-6l-2 3h-4l-2-3H2zM2.5 16h6l1.5 2h4l1.5-2h6",
 };
 return <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
  <path d={paths[name]}/>
 </svg>;
}

export default function WorkspaceFrame({children}:{children:ReactNode}){
 const pathname=usePathname();
 const router=useRouter();
 const {me,loading,error,notice,inboxUnread,setError,setNotice,load,logout}=useWorkspace();

 useEffect(()=>{
  if(!loading&&!me)router.replace("/login");
 },[loading,me,router]);

 if(!me)return <main className="signin-shell">
  <div className="signin-card signin-loading" role="status" aria-live="polite">
   <div className="brand-mark" aria-hidden="true">S</div>
   <p className="eyebrow">SOCIAL MEDIA HANDLER</p>
   <h1>{loading?"Preparing your workspace":"Returning to sign in"}</h1>
   <span className="loading-dot" aria-hidden="true"/>
   <p className="text-sm text-slate-500">{loading?"Checking your secure session…":"Your session has ended."}</p>
  </div>
 </main>;

 const activePage=navigation.find(item=>item.href===pathname)?.label||"Workspace";

 return <div className="app-shell">
  <a href="#page-content" className="skip-link">Skip to page content</a>
  <aside className="app-sidebar" aria-label="Workspace">
   <Link href="/dashboard" className="brand-lockup" aria-label="Social Media Handler home">
    <span className="brand-mark" aria-hidden="true">S</span>
    <span><strong>Social Media</strong><small>HANDLER</small></span>
   </Link>
   <div className="sidebar-workspace"><span>YOUR WORKSPACE</span><strong>Publishing studio</strong></div>
   <nav className="sidebar-nav" aria-label="Main navigation">
    {navigation.map(item=><Link key={item.href} href={item.href} className="sidebar-link" aria-current={pathname===item.href?"page":undefined}>
     <NavigationIcon name={item.icon}/>
     <span>{item.label}</span>
     {item.href==="/inbox"&&inboxUnread>0&&<span className="nav-count">{inboxUnread}</span>}
    </Link>)}
   </nav>
   <div className="sidebar-footer">
    <span className="account-avatar" aria-hidden="true">{me.email.slice(0,1).toUpperCase()}</span>
    <span className="sidebar-user-copy"><strong>Signed in</strong><small>{me.email}</small></span>
    <button onClick={()=>void logout()} className="sidebar-signout" aria-label="Sign out">
     <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      <path d="M10 17l5-5-5-5M15 12H3M12 3h7a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-7"/>
     </svg>
    </button>
   </div>
  </aside>
  <main className="workspace-main">
   <header className="workspace-topbar">
    <div className="workspace-topbar-inner">
     <div><p className="topbar-overline">WORKSPACE</p><p className="topbar-title">{activePage}</p></div>
     {pathname!=="/create"&&<Link href="/create" className="topbar-cta"><span aria-hidden="true">+</span>New post</Link>}
    </div>
   </header>
   <div className="dashboard-content">
    {error&&<div role="alert" className="workspace-alert workspace-alert-error">
     <span>{error}</span><button onClick={()=>{setError("");void load();}}>Retry</button>
    </div>}
    {notice&&<div role="status" className="workspace-alert workspace-alert-success">
     <span>{notice}</span><button onClick={()=>setNotice("")}>Dismiss</button>
    </div>}
    {loading&&<p className="dashboard-loading" role="status">Refreshing your workspace…</p>}
    <div id="page-content">{children}</div>
   </div>
  </main>
 </div>;
}
