"use client";

import Link from "next/link";
import {useWorkspace} from "@/features/workspace/WorkspaceProvider";
import type {Draft} from "@/shared/types/workspace";

const shortcuts=[
 {href:"/create",title:"Create content",detail:"Write, adapt, and schedule a post."},
 {href:"/accounts",title:"Manage accounts",detail:"Connect or review social channels."},
 {href:"/inbox",title:"Open inbox",detail:"Review comments and mentions."},
 {href:"/analytics",title:"View analytics",detail:"See account metrics and insights."},
];

function scheduledDate(value:string|null){
 if(!value)return "Time not set";
 const date=new Date(value);
 return Number.isNaN(date.getTime())
  ?"Time unavailable"
  :new Intl.DateTimeFormat(undefined,{month:"short",day:"numeric",hour:"numeric",minute:"2-digit"}).format(date);
}

function formatName(draft:Draft){
 return draft.content_format==="story"?"Story":draft.content_format==="reel"?"Reel":"Feed post";
}

export default function OverviewPage(){
 const {accounts,drafts,inboxUnread,analyticsReport,audienceChart,loading}=useWorkspace();
 const connected=accounts.filter(account=>account.configured);
 const disconnected=accounts.filter(account=>!account.configured);
 const draftCount=drafts.filter(draft=>draft.status==="draft").length;
 const scheduled=drafts
  .filter(draft=>draft.status==="scheduled"&&draft.scheduled_for)
  .sort((a,b)=>new Date(a.scheduled_for!).getTime()-new Date(b.scheduled_for!).getTime());
 const failed=drafts.filter(draft=>draft.status==="failed"||draft.latest_attempt?.status==="unknown");
 const attentionCount=failed.length+inboxUnread+disconnected.length;
 const topAudience=[...audienceChart].filter(item=>item.value>0).sort((a,b)=>b.value-a.value).slice(0,3);

 return <div className="page-stack dashboard-page">
  <header className="dashboard-hero">
   <div className="hero-copy">
    <p className="eyebrow">WORKSPACE OVERVIEW</p>
    <h1>Everything important, at a glance.</h1>
    <p>Track publishing, catch issues, and jump straight into the work that needs you.</p>
    <nav className="mt-5 flex flex-wrap gap-2" aria-label="Quick actions">
     {shortcuts.map(item=><Link key={item.href} href={item.href} className="rounded-lg border border-white/20 bg-white/10 px-3 py-2 text-sm font-medium text-white transition hover:bg-white/20">
      {item.title}
     </Link>)}
    </nav>
   </div>
   <div className="dashboard-stats" aria-label="Workspace overview">
    <div className="stat-tile"><span>Connected accounts</span><strong>{loading?"—":connected.length}</strong><small>{loading?"Checking accounts":connected.length?"Ready to publish":"No accounts connected"}</small></div>
     <div className="stat-tile"><span>Drafts waiting</span><strong>{loading?"—":draftCount}</strong><small>{loading?"Checking publishing queue":`${scheduled.length} scheduled`}</small></div>
     <div className="stat-tile"><span>Needs attention</span><strong>{loading?"—":attentionCount}</strong><small>{loading?"Checking alerts":`${failed.length} failed · ${inboxUnread} unread`}</small></div>
   </div>
  </header>

  <div className="grid gap-4 xl:grid-cols-2">
   <section aria-labelledby="attention-heading" className="page-panel dashboard-card">
    <div className="flex items-start justify-between gap-3">
     <div><p className="eyebrow">PRIORITIES</p><h2 id="attention-heading">Needs attention</h2></div>
     <span className={`status-pill ${attentionCount?"status-danger":"status-success"}`}>{loading?"Checking…":attentionCount?`${attentionCount} items`:"All clear"}</span>
    </div>
    {loading
     ?<p className="mt-4 text-sm text-slate-500">Checking accounts, publishing results, and unread interactions…</p>
     :attentionCount===0
      ?<p className="mt-4 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800">No failed posts, disconnected accounts, or unread interactions need action.</p>
      :<ul className="mt-3 space-y-2">
       {failed.length>0&&<li><Link href="/posts" className="flex items-center justify-between gap-3 rounded-lg border p-3 text-sm hover:bg-slate-50">
        <span><strong className="block">{failed.length} publishing result{failed.length===1?"":"s"} to review</strong><span className="text-xs text-slate-500">Check errors or confirm uncertain outcomes before retrying.</span></span><span aria-hidden="true">→</span>
       </Link></li>}
       {inboxUnread>0&&<li><Link href="/inbox" className="flex items-center justify-between gap-3 rounded-lg border p-3 text-sm hover:bg-slate-50">
        <span><strong className="block">{inboxUnread} unread interaction{inboxUnread===1?"":"s"}</strong><span className="text-xs text-slate-500">Review comments and mentions in your inbox.</span></span><span aria-hidden="true">→</span>
       </Link></li>}
       {disconnected.length>0&&<li><Link href="/accounts" className="flex items-center justify-between gap-3 rounded-lg border p-3 text-sm hover:bg-slate-50">
        <span><strong className="block">{disconnected.length} account{disconnected.length===1?"":"s"} need authorization</strong><span className="text-xs text-slate-500">Reconnect accounts before publishing to them.</span></span><span aria-hidden="true">→</span>
       </Link></li>}
      </ul>}
   </section>

   <section aria-labelledby="schedule-heading" className="page-panel dashboard-card">
    <div className="flex items-start justify-between gap-3">
     <div><p className="eyebrow">PUBLISHING QUEUE</p><h2 id="schedule-heading">Coming up</h2></div>
     <Link href="/posts" className="text-sm font-medium text-indigo-700 hover:underline">View posts</Link>
    </div>
    {loading
     ?<p className="mt-4 text-sm text-slate-500">Loading scheduled posts…</p>
     :scheduled.length===0
      ?<div className="mt-4 rounded-lg bg-slate-50 p-4">
       <p className="text-sm font-medium">Nothing scheduled yet</p>
       <p className="mt-1 text-xs text-slate-500">Plan your next post and it will appear here.</p>
       <Link href="/create" className="mt-3 inline-block text-sm font-medium text-indigo-700 hover:underline">Create a post →</Link>
      </div>
      :<ul className="mt-3 space-y-2">{scheduled.slice(0,3).map(draft=><li key={draft.id} className="rounded-lg border p-3">
       <div className="flex flex-wrap items-start justify-between gap-2">
        <p className="text-sm font-semibold">{draft.account_name} <span className="font-normal text-slate-500">· {draft.platform}</span></p>
        <time className="text-xs text-slate-500" dateTime={draft.scheduled_for||undefined}>{scheduledDate(draft.scheduled_for)}</time>
       </div>
       <p className="mt-1 text-xs text-indigo-700">{formatName(draft)}</p>
       <p className="mt-1 line-clamp-2 text-sm text-slate-600">{draft.text||"Media post"}</p>
      </li>)}</ul>}
   </section>
  </div>

  <section aria-labelledby="performance-heading" className="page-panel dashboard-card">
   <div className="flex flex-wrap items-start justify-between gap-3">
    <div><p className="eyebrow">PERFORMANCE SNAPSHOT</p><h2 id="performance-heading">Audience by account</h2>
     <p className="mt-1 text-xs text-slate-500">Latest available account-level audience metrics. Platform definitions may differ.</p>
    </div>
    <Link href="/analytics" className="text-sm font-medium text-indigo-700 hover:underline">Open analytics →</Link>
   </div>
   {topAudience.length>0
    ?<ul className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{topAudience.map(item=><li key={item.name} className="rounded-lg border p-4">
     <p className="truncate text-sm font-medium" title={item.name}>{item.name}</p>
     <p className="mt-2 text-2xl font-semibold tracking-tight">{new Intl.NumberFormat(undefined,{notation:"compact",maximumFractionDigits:1}).format(item.value)}</p>
     <p className="mt-1 text-xs text-slate-500">audience</p>
    </li>)}</ul>
    :<p className="mt-4 rounded-lg bg-slate-50 p-4 text-sm text-slate-600">
     {loading?"Loading account metrics…":analyticsReport?.accounts.length
      ?"No audience snapshots are available yet. Check Analytics for supported metrics."
      :"Connect an account and collect metrics to see performance here."}
    </p>}
  </section>
 </div>;
}
