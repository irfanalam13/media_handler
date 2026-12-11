"use client";

import {useRouter} from "next/navigation";
import {useWorkspace} from "@/features/workspace/WorkspaceProvider";
import PageHeader from "@/features/workspace/PageHeader";
import {localDate} from "@/shared/utils/date";

export default function PostsPage(){
 const router=useRouter();
 const {drafts,view,setView,calendar,editDraft,scheduleDraft,publishDraft,publishCrossPost}=useWorkspace();

 return <section className="page-panel posts-panel">
  <PageHeader eyebrow="CONTENT LIBRARY" title="Posts" description="Review drafts, scheduled content, and published versions across your connected accounts." actions={
   <div className="posts-view-switch" role="group" aria-label="Choose posts view">
    <button type="button" onClick={()=>setView("posts")} aria-pressed={view==="posts"}>List</button>
    <button type="button" onClick={()=>setView("calendar")} aria-pressed={view==="calendar"}>Calendar</button>
   </div>
  }/>
  {view==="calendar"
   ?<div className="calendar-list">{calendar.length===0?<p className="empty-state">Nothing scheduled or drafted.</p>:calendar.map(([day,items])=><div key={day} className="calendar-day">
    <h2 className="text-sm font-semibold">{day}</h2><ul className="mt-2 space-y-2">{items.map(draft=><li key={draft.id} className="calendar-item">
     <span>{draft.text||"Untitled draft"}</span><span className="ml-2 text-xs text-slate-500">· {draft.status} · {localDate(draft.scheduled_for)}</span>
    </li>)}</ul>
   </div>)}</div>
   :<div className="post-list">{drafts.length===0?<p className="empty-state">No posts yet. Create a draft to start building your publishing queue.</p>:drafts.map(draft=>{
    const versions=draft.content?drafts.filter(item=>item.content===draft.content):[];
    const firstVersion=!draft.content||versions[0]?.id===draft.id;
    const canPublish=draft.status!=="publishing"&&draft.status!=="published";
    const statusTone=draft.status==="published"?"status-success":draft.status==="failed"?"status-danger":draft.status==="publishing"?"status-progress":draft.status==="scheduled"?"status-scheduled":"status-neutral";
    const retryLabel=draft.status==="failed"?draft.latest_attempt?.safe_to_retry?"Retry failed version":"Verify outcome & retry":"Publish…";
    return <article key={draft.id} className="post-card rounded-lg border p-3">
     <div className="flex flex-wrap items-center justify-between gap-2"><p className="font-medium">{draft.account_name} · {draft.platform}</p><span className={`status-pill ${statusTone}`}>{draft.status}</span></div>
     <p className="mt-1 text-xs text-indigo-700">{draft.content?`Platform version in cross-post ${draft.content} · `:""}{draft.content_format==="story"?"Story":draft.content_format==="reel"?"Reel / short video":"Feed post"}</p>
     <p className="mt-2 whitespace-pre-wrap text-sm">{draft.text||"Untitled draft"}</p>
     <p className="mt-2 text-xs text-slate-500">{localDate(draft.scheduled_for)}{draft.media.length?` · ${draft.media.length} media asset${draft.media.length===1?"":"s"}`:""}</p>
     {draft.latest_attempt&&<div className={`mt-2 rounded p-2 text-xs ${draft.latest_attempt.status==="unknown"?"bg-amber-50 text-amber-900":"bg-slate-50 text-slate-600"}`}>
      <p>Attempt {draft.latest_attempt.attempt_number}: {draft.latest_attempt.status}{draft.latest_attempt.error_code?` · ${draft.latest_attempt.error_code}`:""}</p>
      {draft.latest_attempt.message&&<p className="mt-1">{draft.latest_attempt.message}</p>}
     </div>}
     {draft.status==="published"&&draft.external_post_id&&<p className="mt-2 text-xs text-emerald-700">Published ID: {draft.external_post_id}</p>}
     <div className="mt-3 flex flex-wrap gap-2">
      <button onClick={()=>{editDraft(draft);router.push("/create#quick-compose");}} className="rounded border px-3 py-1 text-xs">Edit version</button>
      <button onClick={()=>void scheduleDraft(draft)} disabled={draft.status==="publishing"||draft.status==="published"} className="rounded border px-3 py-1 text-xs disabled:opacity-50">Schedule</button>
      <button onClick={()=>void publishDraft(draft)} disabled={!canPublish} className="rounded bg-slate-900 px-3 py-1 text-xs text-white disabled:opacity-50">{retryLabel}</button>
      {draft.content&&firstVersion&&<button onClick={()=>void publishCrossPost(draft.content!,versions)} className="rounded bg-indigo-700 px-3 py-1 text-xs text-white">Publish all versions</button>}
     </div>
    </article>;
   })}</div>}
 </section>;
}
