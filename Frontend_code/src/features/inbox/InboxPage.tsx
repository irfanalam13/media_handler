"use client";

import {useWorkspace} from "@/features/workspace/WorkspaceProvider";
import PageHeader from "@/features/workspace/PageHeader";
import {inputClass} from "@/shared/styles/form";

export default function InboxPage(){
 const {
  inbox,inboxUnread,inboxNextPage,inboxFilter,analysisAvailability,replyAvailability,replyLanguage,syncingInbox,
  replyPreferences,replyEdits,replyBusyId,savingReplyPreferences,confirmSensitiveReplies,confirmUnknownReplies,
  setInboxFilter,setReplyLanguage,setReplyPreferences,setReplyEdits,setConfirmSensitiveReplies,
  setConfirmUnknownReplies,requestInboxSync,requestCommentAnalysis,refreshInbox,markAllInteractionsRead,
  loadMoreInbox,retryCommentAnalysis,generateInboxReply,saveInboxReply,approveInboxReply,publishInboxReply,
  rejectInboxReply,updateInteractionRead,saveReplyPreferences,
 }=useWorkspace();

 return <div className="page-stack inbox-page">
  <section className="page-panel inbox-main">
   <PageHeader eyebrow="COMMUNITY" title="Unified inbox" description={`${inboxUnread} unread · provider webhooks and polling where supported.`} actions={
    <div className="inbox-actions">
     <button onClick={()=>void requestInboxSync()} disabled={syncingInbox} className="rounded-lg bg-slate-900 px-3 py-2 text-sm text-white disabled:opacity-50">{syncingInbox?"Queueing…":"Sync now"}</button>
     <button onClick={()=>void requestCommentAnalysis()} disabled={!analysisAvailability.available} className="rounded-lg border px-3 py-2 text-sm disabled:opacity-50">Analyze pending</button>
     <button onClick={()=>void refreshInbox()} className="rounded-lg border px-3 py-2 text-sm">Refresh</button>
     <button onClick={()=>void markAllInteractionsRead()} disabled={inboxUnread===0} className="rounded-lg border px-3 py-2 text-sm disabled:opacity-50">Mark all read</button>
    </div>
   }/>
   <p className="mt-2 text-xs text-slate-500">{analysisAvailability.available?"AI analysis is enabled. Comment text is sent to Gemini for classification only; no replies or moderation actions are automated.":analysisAvailability.detail}</p>
   <div className="mt-4 max-w-xs">
    <label className="block text-xs text-slate-600">Reply language
     <input className={inputClass} value={replyLanguage} onChange={event=>setReplyLanguage(event.target.value)} placeholder="auto (match comment)"/>
    </label>
    <p className="mt-1 text-xs text-slate-500">{replyAvailability.available?"AI replies are drafts only. Publishing always requires your approval.":replyAvailability.detail}</p>
   </div>
   <div className="inbox-filters" role="group" aria-label="Filter inbox">
    <button onClick={()=>{setInboxFilter("all");void refreshInbox("all");}} aria-pressed={inboxFilter==="all"}>All</button>
    <button onClick={()=>{setInboxFilter("unread");void refreshInbox("unread");}} aria-pressed={inboxFilter==="unread"}>Unread</button>
   </div>
   {inbox.length===0?<p className="mt-4 text-sm text-slate-500">No interactions have been collected yet. Connect eligible accounts and sync published posts.</p>
    :<ul className="inbox-list">{inbox.map(item=><li key={item.id} className={`inbox-item rounded-lg border p-3 text-sm ${item.is_read?"":"border-l-4 border-l-blue-600"}`}>
     <div className="flex flex-wrap items-center justify-between gap-2">
      <p className="font-medium">{item.author||"Unknown author"} · {item.interaction_type} · {item.account_name} ({item.platform})</p>
      <span className={`text-xs ${item.is_read?"text-slate-500":"font-semibold text-blue-700"}`}>{item.is_read?"Read":"Unread"}</span>
     </div>
     <p className="mt-2 whitespace-pre-wrap">{item.text||"No text provided by the platform."}</p>
     <p className="mt-1 text-xs text-slate-500">{item.occurred_at?new Date(item.occurred_at).toLocaleString():"Time unavailable"}{item.post_id?` · Post ${item.post_id}`:""}</p>
     {Object.keys(item.metrics||{}).length>0&&<p className="mt-1 text-xs text-slate-500">{Object.entries(item.metrics).map(([key,value])=>`${key.replaceAll("_"," ")}: ${value}`).join(" · ")}</p>}
     {item.analysis_status==="completed"&&<div className="mt-3 rounded bg-slate-50 p-3 text-xs">
      <p className="font-semibold">AI comment intelligence · {item.analysis_result.category||"other"} · {item.analysis_result.sentiment||"unknown"}</p>
      <p className="mt-1">Priority: {item.analysis_result.priority||"unknown"} ({item.analysis_result.priority_score??"—"}/100) · urgency: {item.analysis_result.urgency||"unknown"} · language: {item.analysis_result.language||"und"}</p>
      <p className="mt-1">Spam score: {item.analysis_result.spam_score??"—"} · {item.analysis_result.requires_reply?"Reply suggested":"No reply needed"} · {item.analysis_result.suggested_action||"review_manually"}{item.analysis_result.important?" · Important":""}</p>
      {item.analysis_result.rationale&&<p className="mt-1 text-slate-600">{item.analysis_result.rationale}</p>}
     </div>}
     {item.analysis_status!=="completed"&&<p className="mt-2 text-xs text-slate-500">AI analysis: {item.analysis_status}{item.analysis_error_code?` (${item.analysis_error_code})`:""}</p>}
     {item.analysis_status==="failed"&&analysisAvailability.available&&<button onClick={()=>void retryCommentAnalysis(item)} className="mt-1 text-xs underline">Retry analysis</button>}
     {item.interaction_type==="comment"&&<div className="mt-3 rounded-lg border border-indigo-100 bg-indigo-50/50 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2"><p className="font-semibold text-indigo-950">AI reply assistant</p>{item.reply_draft&&<span className="rounded-full bg-white px-2 py-1 text-xs capitalize text-slate-600">{item.reply_draft.status}</span>}</div>
      {item.reply_draft&&<div className="mt-2 text-xs">
       <p>Language: {item.reply_draft.language} · Safety: <span className="font-medium capitalize">{item.reply_draft.safety_status}</span></p>
       {item.reply_draft.safety_reason&&<p className="mt-1 text-amber-800">{item.reply_draft.safety_reason}</p>}
       {item.reply_draft.latest_attempt&&<p className={`mt-1 ${item.reply_draft.latest_attempt.status==="unknown"?"text-amber-800":"text-slate-500"}`}>Publication attempt {item.reply_draft.latest_attempt.attempt_number}: {item.reply_draft.latest_attempt.status}{item.reply_draft.latest_attempt.error_code?` · ${item.reply_draft.latest_attempt.error_code}`:""}{item.reply_draft.latest_attempt.message?` · ${item.reply_draft.latest_attempt.message}`:""}</p>}
      </div>}
      {item.reply_draft&&item.reply_draft.status!=="published"&&item.reply_draft.status!=="publishing"&&<label className="mt-2 block text-xs text-slate-600">Edit the suggested reply
       <textarea className={`${inputClass} h-24 bg-white`} value={replyEdits[item.id]??item.reply_draft.text} onChange={event=>{setReplyEdits(previous=>({...previous,[item.id]:event.target.value}));setConfirmSensitiveReplies(previous=>({...previous,[item.id]:false}));}}/>
      </label>}
      {item.reply_draft?.status==="published"&&<p className="mt-2 text-xs text-emerald-800">Published to {item.platform}{item.reply_draft.external_reply_id?` · Reply ID ${item.reply_draft.external_reply_id}`:""}.</p>}
      {item.reply_draft?.status==="publishing"&&<p className="mt-2 text-xs text-amber-800">Reply publication is in progress. Editing and retrying are disabled.</p>}
      {item.reply_draft?.latest_attempt?.status==="unknown"&&!item.reply_draft.latest_attempt.safe_to_retry&&<label className="mt-3 flex items-start gap-2 text-xs text-amber-900">
       <input type="checkbox" className="mt-0.5" checked={!!confirmUnknownReplies[item.id]} onChange={event=>setConfirmUnknownReplies(previous=>({...previous,[item.id]:event.target.checked}))}/>
       <span>I checked the platform and confirm this reply was not published. Retrying without checking may create a duplicate.</span>
      </label>}
      <div className="mt-3 flex flex-wrap gap-2">
       {item.reply_draft?.status!=="published"&&item.reply_draft?.status!=="publishing"&&item.reply_draft?.status!=="approved"&&<button disabled={!replyAvailability.available||replyBusyId===item.id} onClick={()=>void generateInboxReply(item)} className="rounded-lg bg-indigo-700 px-3 py-2 text-xs text-white disabled:opacity-50">{replyBusyId===item.id?"Working…":item.reply_draft?"Regenerate reply":"Generate reply"}</button>}
       {item.reply_draft&&item.reply_draft.status!=="published"&&item.reply_draft.status!=="publishing"&&<button disabled={replyBusyId===item.id} onClick={()=>void saveInboxReply(item)} className="rounded-lg border bg-white px-3 py-2 text-xs disabled:opacity-50">Save edits & safety-check</button>}
       {item.reply_draft?.status==="draft"&&<button disabled={replyBusyId===item.id||!confirmSensitiveReplies[item.id]||(replyEdits[item.id]??item.reply_draft.text)!==item.reply_draft.text} onClick={()=>void approveInboxReply(item)} className="rounded-lg bg-slate-900 px-3 py-2 text-xs text-white disabled:opacity-50">Approve reply</button>}
       {item.reply_draft?.status==="approved"&&<button disabled={replyBusyId===item.id||(item.reply_draft.latest_attempt?.status==="unknown"&&!item.reply_draft.latest_attempt.safe_to_retry&&!confirmUnknownReplies[item.id])} onClick={()=>void publishInboxReply(item)} className="rounded-lg bg-emerald-700 px-3 py-2 text-xs text-white disabled:opacity-50">Publish approved reply</button>}
       {item.reply_draft&&item.reply_draft.status!=="published"&&item.reply_draft.status!=="publishing"&&<button disabled={replyBusyId===item.id} onClick={()=>void rejectInboxReply(item)} className="rounded-lg border bg-white px-3 py-2 text-xs disabled:opacity-50">Reject</button>}
      </div>
      {item.reply_draft?.status==="draft"&&<label className="mt-3 flex items-start gap-2 text-xs text-slate-700">
       <input type="checkbox" className="mt-0.5" checked={!!confirmSensitiveReplies[item.id]} onChange={event=>setConfirmSensitiveReplies(previous=>({...previous,[item.id]:event.target.checked}))}/>
       <span>{item.reply_draft.safety_status==="sensitive"?"I reviewed this sensitive reply and explicitly approve it for publication.":"I reviewed this reply and approve it for publication."}{item.reply_draft.safety_status==="inappropriate"&&<span className="block text-red-700">This reply is flagged as inappropriate and cannot be approved.</span>}</span>
      </label>}
     </div>}
     <button onClick={()=>void updateInteractionRead(item,!item.is_read)} className="mt-2 text-xs underline">{item.is_read?"Mark unread":"Mark read"}</button>
    </li>)}</ul>}
   {inboxNextPage&&<button onClick={()=>void loadMoreInbox()} className="mt-4 rounded-lg border px-3 py-2 text-sm">Load older interactions</button>}
   <p className="mt-4 text-xs text-slate-500">AI classifications are suggestions, not moderation or reply actions. Publishing an approved reply always requires your action.</p>
  </section>
  <section className="page-panel inbox-preferences">
   <div className="preferences-heading"><p className="eyebrow">PERSONALIZATION</p><h2 className="font-semibold">Reply assistant preferences</h2></div>
   <label className="mt-3 block text-sm">Preferred communication style
    <textarea className={`${inputClass} h-20`} maxLength={2000} value={replyPreferences.communication_style} onChange={event=>setReplyPreferences(previous=>({...previous,communication_style:event.target.value}))}/>
   </label>
   <label className="mt-3 block text-sm">Business or project knowledge
    <textarea className={`${inputClass} h-28`} maxLength={10000} value={replyPreferences.business_knowledge} onChange={event=>setReplyPreferences(previous=>({...previous,business_knowledge:event.target.value}))} placeholder="Facts the assistant may use when answering questions"/>
   </label>
   <button disabled={savingReplyPreferences} onClick={()=>void saveReplyPreferences()} className="mt-3 rounded-lg border px-4 py-2 text-sm disabled:opacity-50">{savingReplyPreferences?"Saving…":"Save preferences"}</button>
   <p className="mt-3 text-xs text-slate-500">For reply generation, comment text and supplied business knowledge are sent to Gemini. Avoid secrets or private personal data. Replies are never published automatically.</p>
  </section>
 </div>;
}
