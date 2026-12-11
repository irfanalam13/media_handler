"use client";

import {useWorkspace} from "@/features/workspace/WorkspaceProvider";
import PageHeader from "@/features/workspace/PageHeader";

const starterPrompts=[
 "Summarize my unread comments",
 "Draft a reply to the latest comment",
 "Review recent post performance",
];

export default function AgentPage(){
 const {
  agentConversations,agentConversationId,agentMessages,agentActions,agentPrompt,agentBusy,agentPaused,
  confirmUnknownAgentPosts,setAgentPrompt,setAgentEmergencyStop,startAgentConversation,selectAgentConversation,
  deleteAgentConversation,runAgentMessage,resolveAgentAction,setConfirmUnknownAgentPosts,
 }=useWorkspace();

 return <section className="page-panel agent-panel">
  <PageHeader eyebrow="AI WORKSPACE" title="Social media agent" description="Inspect inbox and analytics, prepare replies, and create post drafts. Publishing and scheduling always require your confirmation." actions={
   <div className="agent-toolbar">
    {agentConversations.length>0&&<select aria-label="Select conversation" className="rounded-lg border px-3 py-2 text-sm" value={agentConversationId??""} onChange={event=>{
     const conversation=agentConversations.find(item=>item.id===Number(event.target.value));
     if(conversation)selectAgentConversation(conversation);
    }}>
     <option value="" disabled>Select conversation</option>
     {agentConversations.map(conversation=><option key={conversation.id} value={conversation.id}>{conversation.title.slice(0,60)}</option>)}
    </select>}
    <button onClick={startAgentConversation} className="rounded-lg border px-3 py-2 text-sm">New conversation</button>
    <button onClick={()=>void setAgentEmergencyStop(!agentPaused)} className={`rounded-lg border px-3 py-2 text-sm ${agentPaused?"border-emerald-300 text-emerald-800":"border-red-300 text-red-800"}`}>
     {agentPaused?"Resume agent":"Emergency stop"}
    </button>
    {agentConversationId&&<button onClick={()=>void deleteAgentConversation()} className="rounded-lg border px-3 py-2 text-sm text-red-700">Delete conversation</button>}
   </div>
  }/>
  {agentPaused&&<p className="mt-3 rounded-lg bg-red-50 p-3 text-sm text-red-800">Emergency stop is active. Agent runs and pending action confirmations are blocked; cancelling actions remains available.</p>}
  <div className="agent-transcript">
   {agentMessages.length===0?<div className="agent-empty-state">
    <p className="eyebrow">GET STARTED</p>
    <h2>What would you like to work on?</h2>
    <p>Ask for an insight or choose a starting point. You review every reply and publishing action.</p>
    <div className="agent-prompt-suggestions">
     {starterPrompts.map(prompt=><button key={prompt} type="button" onClick={()=>setAgentPrompt(prompt)}>{prompt}</button>)}
    </div>
   </div>
    :agentMessages.map((message,index)=><article key={`${index}-${message.role}`} className={`agent-message ${message.role==="assistant"?"agent-message-assistant":"agent-message-user"}`}>
     <p className="mb-1 text-xs font-semibold uppercase text-slate-500">{message.role==="assistant"?"Agent":"You"}</p>
     <p className="whitespace-pre-wrap">{message.content}</p>
     {message.tool_calls&&message.tool_calls.length>0&&<p className="mt-2 text-xs text-slate-500">Tools used: {message.tool_calls.map(call=>call.name).join(", ")}</p>}
    </article>)}
  </div>
  <form onSubmit={runAgentMessage} className="agent-composer">
   <textarea className="mt-1 min-h-14 w-full flex-1 rounded-lg border border-slate-300 p-2.5 text-sm" maxLength={2000} value={agentPrompt} onChange={event=>setAgentPrompt(event.target.value)} placeholder="Tell the agent what you need…" disabled={agentBusy||agentPaused}/>
   <button disabled={agentBusy||agentPaused||!agentPrompt.trim()} className="rounded-lg bg-indigo-700 px-4 py-2 text-sm text-white disabled:opacity-50">{agentPaused?"Agent paused":agentBusy?"Working…":"Ask agent"}</button>
  </form>
  <p className="mt-2 text-xs text-slate-500">Conversation history is saved to your account. Actions are owner-scoped; publishing and scheduling require separate confirmation.</p>
  {agentActions.length>0&&<div className="agent-actions-list">
   <h2 className="text-sm font-semibold">Agent actions</h2>
   {agentActions.map(action=><article key={action.id} className="rounded-lg border p-3">
    <div className="flex flex-wrap items-center justify-between gap-2">
     <p className="text-sm font-medium">{action.tool_name==="publish_post"?"Publish post":action.tool_name==="publish_reply"?"Publish approved reply":action.tool_name==="schedule_post"?"Schedule post":action.tool_name}{action.summary.account_name?` · ${action.summary.account_name} (${action.summary.platform})`:""}</p>
     <span className={`rounded-full px-2 py-1 text-xs capitalize ${action.status==="pending"?"bg-amber-100 text-amber-900":"bg-slate-100 text-slate-600"}`}>{action.status}</span>
    </div>
    {action.summary.comment&&<p className="mt-2 text-xs text-slate-500">Comment: {action.summary.comment}</p>}
    {action.summary.text&&<p className="mt-2 whitespace-pre-wrap rounded bg-slate-50 p-2 text-sm">{action.summary.text}</p>}
    {typeof action.arguments.scheduled_for==="string"&&<p className="mt-2 text-xs text-slate-500">Requested time: {new Date(action.arguments.scheduled_for).toLocaleString()}</p>}
    {action.status==="pending"&&<div className="mt-3">
     {action.requires_not_published_confirmation&&<label className="mb-3 flex items-start gap-2 text-xs text-amber-900">
      <input type="checkbox" className="mt-0.5" checked={!!confirmUnknownAgentPosts[action.id]} onChange={event=>setConfirmUnknownAgentPosts(previous=>({...previous,[action.id]:event.target.checked}))}/>
      <span>I checked the platform and confirm this reply or post was not published. Retrying without checking may create a duplicate.</span>
     </label>}
     <div className="flex gap-2">
      <button disabled={agentPaused} onClick={()=>void resolveAgentAction(action,"confirm")} className="rounded-lg bg-emerald-700 px-3 py-2 text-xs text-white disabled:opacity-50">Confirm action</button>
      <button onClick={()=>void resolveAgentAction(action,"cancel")} className="rounded-lg border px-3 py-2 text-xs">Cancel</button>
     </div>
    </div>}
    {action.status==="completed"&&Object.keys(action.result).length>0&&<p className="mt-2 text-xs text-slate-500">{String(action.result.detail||action.result.status||"Completed.")}</p>}
   </article>)}
  </div>}
 </section>;
}
