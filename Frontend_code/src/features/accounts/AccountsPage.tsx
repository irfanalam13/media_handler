"use client";

import {useWorkspace} from "@/features/workspace/WorkspaceProvider";
import PageHeader from "@/features/workspace/PageHeader";
import {platforms} from "@/shared/config/platforms";

export default function AccountsPage(){
 const {accounts,providers,connectProvider,disconnectAccount,subscribeWebhook}=useWorkspace();

 return <section className="page-panel accounts-panel">
  <PageHeader eyebrow="CHANNELS" title="Connected accounts" description="Authorize accounts through each platform. Your app must have the required API access and scopes."/>
  {accounts.length===0?<p className="mt-5 text-sm text-slate-500">No social accounts connected yet.</p>
   :<ul className="account-list">{accounts.map(account=><li key={account.id} className="account-list-item">
    <div className="account-list-identity"><span className={`platform-monogram platform-${account.platform}`} aria-hidden="true">{account.platform.slice(0,2).toUpperCase()}</span><div><p className="font-medium">{account.display_name}</p><p className="mt-1 text-xs text-slate-500">{account.platform}</p></div></div>
    <span className={`status-pill ${account.configured?"status-success":"status-neutral"}`}>{account.configured?"Authorized":"Not connected"}</span>
    <div className="flex flex-wrap items-center gap-3">
     {account.webhook_status&&<span className="webhook-status">{account.webhook_status==="subscribed"?"Realtime updates":"Polling only"}</span>}
     {account.configured&&account.webhook_status==="polling_only"&&<button onClick={()=>void subscribeWebhook(account)} className="text-xs underline">Enable webhook</button>}
     {account.configured&&<button onClick={()=>void disconnectAccount(account)} className="text-xs text-red-700 underline">Disconnect</button>}
    </div>
   </li>)}</ul>}
  <div className="connect-platforms">{platforms.map(platform=>{
   const provider=providers.find(item=>item.platform===platform);
   return <div key={platform} className="rounded-lg border p-3">
    <div className="platform-connect-heading"><span className={`platform-monogram platform-${platform}`} aria-hidden="true">{platform.slice(0,2).toUpperCase()}</span><strong>{provider?.name||platform}</strong></div>
    <button disabled={!provider?.available} onClick={()=>connectProvider(platform)} className="platform-connect-button">
     {provider?.available?"Connect account":"Unavailable"}
    </button>
    {!provider?.available&&<p className="mt-2 text-xs text-slate-500">{provider?.detail||"Checking configuration…"}</p>}
   </div>;
  })}</div>
 </section>;
}
