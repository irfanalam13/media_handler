"use client";
import {ChangeEvent,FormEvent,useCallback,useEffect,useMemo,useRef,useState} from "react";
import {api,ApiError} from "@/lib/api";
import {BarChart,Bar,XAxis,YAxis,Tooltip,ResponsiveContainer} from "recharts";

type Account={id:number;platform:string;external_account_id:string;display_name:string;configured:boolean;scopes:string[];token_expires_at:string|null;webhook_status:string|null};
type ProviderStatus={platform:string;name:string;available:boolean;detail:string};
type SocialComment={id:string;text:string;author:string;created_at:string|null;metrics?:Record<string,number>};
type PublishingAttempt={id:number;attempt_number:number;status:"queued"|"publishing"|"succeeded"|"failed"|"unknown";error_code:string;message:string;external_post_id:string;safe_to_retry:boolean};
type Draft={id:number;content:number|null;account:number;account_name:string;platform:string;text:string;media:number[];status:string;scheduled_for:string|null;external_post_id:string;latest_attempt:PublishingAttempt|null};
type MediaAsset={id:number;file:string|null;filename:string;content_type:string;created_at:string};
type ContentPublishResult={content_id:number;queued_count:number;variants:{draft_id:number;status:string;queued:boolean;detail:string;code?:string;task_id?:string}[]};
type AnalyticsAccount={account_id:number;account_name:string;platform:string;sample_count:number;latest_collected_at:string|null;metrics:Record<string,number>;changes:Record<string,number>;evidence_keys:Record<string,string>;history:{collected_at:string;metrics:Record<string,number>}[]};
type AnalyticsEvidence={account_id:number;account:string;platform:string;metric:string;value:number;period_days?:number};
type AnalyticsReport={period_days:number;accounts:AnalyticsAccount[];comparisons:Record<string,{account_id:number;account_name:string;platform:string;value:number}[]>;evidence:Record<string,AnalyticsEvidence>;content_performance:{available:boolean;detail:string};limitations:string[]};
type AnalyticsAdvice={summary:string;recommendations:{title:string;detail:string;evidence_keys:string[];confidence:"low"|"medium"|"high"}[]};
type AnalysisResult={category:string;sentiment:string;priority:string;urgency:string;requires_reply:boolean;suggested_action:string;language:string;important:boolean;priority_score:number;spam_score:number;rationale:string};
type ReplyPublicationAttempt={attempt_number:number;status:"publishing"|"succeeded"|"failed"|"unknown";error_code:string;message:string;external_reply_id:string;safe_to_retry:boolean};
type ReplyDraft={id:number;text:string;language:string;status:"draft"|"approved"|"publishing"|"published"|"rejected";safety_status:"unreviewed"|"safe"|"sensitive"|"inappropriate";safety_reason:string;external_reply_id:string;approved_at:string|null;published_at:string|null;updated_at:string;latest_attempt:ReplyPublicationAttempt|null};
type ReplyPreferences={communication_style:string;business_knowledge:string};
type SocialInteraction={id:number;account:number;account_name:string;platform:string;interaction_type:"comment"|"mention";external_id:string;post_id:string;author:string;text:string;occurred_at:string|null;is_read:boolean;metrics:Record<string,number>;analysis_status:"pending"|"processing"|"completed"|"failed";analysis_result:Partial<AnalysisResult>;analysis_model:string;analysis_error_code:string;reply_draft:ReplyDraft|null};
type InboxPage={count:number;next:string|null;previous:string|null;results:SocialInteraction[]};
type AnalysisAvailability={available:boolean;detail:string};
type AgentToolCall={name:string;arguments:Record<string,unknown>;result:unknown};
type AgentMessage={role:"user"|"assistant";content:string;tool_calls?:AgentToolCall[]};
type AgentAction={id:number;tool_name:string;arguments:Record<string,unknown>;summary:Record<string,string>;status:"pending"|"completed"|"cancelled";result:Record<string,unknown>;requires_not_published_confirmation:boolean;created_at:string};
type AgentConversation={id:number;title:string;messages:AgentMessage[];actions:AgentAction[];is_running:boolean;created_at:string;updated_at:string};
type AgentRunResult={conversation_id:number;response:string;tool_calls:AgentToolCall[];messages:AgentMessage[];actions:AgentAction[]};
const platforms=["facebook","instagram","linkedin","youtube","x","tiktok"];
const platformPublishingNotes:Record<string,string>={
 facebook:"Text-only Page posts are currently supported.",
 instagram:"Requires exactly one JPEG image and a public HTTPS media URL.",
 linkedin:"Text-only posts are currently supported.",
 x:"Text-only posts are currently supported; keep the version within 280 characters.",
 youtube:"Requires exactly one video. The first caption line becomes the video title.",
 tiktok:"Requires exactly one video. The account privacy setting defaults to SELF_ONLY.",
};
const inputClass="mt-1 w-full rounded-lg border border-slate-300 p-2.5 text-sm";

function rows<T>(data:T[]|{results:T[]}):T[]{return Array.isArray(data)?data:data.results||[]}
function localDate(value:string|null):string{return value?new Date(value).toLocaleString():"Unscheduled"}
function pageFromNext(next:string|null):number|null{
 if(!next)return null;
 const page=Number(new URL(next,window.location.origin).searchParams.get("page"));
 return Number.isInteger(page)&&page>1?page:null;
}

export default function Home(){
 const [me,setMe]=useState<{email:string}|null>(null);
 const [email,setEmail]=useState("");
 const [password,setPassword]=useState("");
 const [drafts,setDrafts]=useState<Draft[]>([]);
 const [accounts,setAccounts]=useState<Account[]>([]);
 const [mediaAssets,setMediaAssets]=useState<MediaAsset[]>([]);
 const [crossPostSource,setCrossPostSource]=useState("");
 const [crossPostAccountIds,setCrossPostAccountIds]=useState<number[]>([]);
 const [crossPostCaptions,setCrossPostCaptions]=useState<Record<number,string>>({});
 const [crossPostCaptionTouched,setCrossPostCaptionTouched]=useState<Record<number,boolean>>({});
 const [crossPostMedia,setCrossPostMedia]=useState<Record<number,number[]>>({});
 const [crossPostSchedules,setCrossPostSchedules]=useState<Record<number,string>>({});
 const [crossPostReviewed,setCrossPostReviewed]=useState<Record<number,boolean>>({});
 const [savingCrossPost,setSavingCrossPost]=useState(false);
 const [uploadingMedia,setUploadingMedia]=useState(false);
 const [adaptingAccountId,setAdaptingAccountId]=useState<number|null>(null);
 const [providers,setProviders]=useState<ProviderStatus[]>([]);
 const [analysisAvailability,setAnalysisAvailability]=useState<AnalysisAvailability>({available:false,detail:"Checking AI configuration…"});
 const [replyAvailability,setReplyAvailability]=useState<AnalysisAvailability>({available:false,detail:"Checking reply assistant…"});
 const [replyPreferences,setReplyPreferences]=useState<ReplyPreferences>({communication_style:"Friendly, clear, helpful, and concise.",business_knowledge:""});
 const [replyLanguage,setReplyLanguage]=useState("auto");
 const [replyEdits,setReplyEdits]=useState<Record<number,string>>({});
 const [replyBusyId,setReplyBusyId]=useState<number|null>(null);
 const [savingReplyPreferences,setSavingReplyPreferences]=useState(false);
 const [confirmSensitiveReplies,setConfirmSensitiveReplies]=useState<Record<number,boolean>>({});
 const [comments,setComments]=useState<SocialComment[]>([]);
 const [inbox,setInbox]=useState<SocialInteraction[]>([]);
 const [inboxUnread,setInboxUnread]=useState(0);
 const [inboxNextPage,setInboxNextPage]=useState<number|null>(null);
 const [inboxFilter,setInboxFilter]=useState<"all"|"unread">("all");
 const [syncingInbox,setSyncingInbox]=useState(false);
 const [error,setError]=useState("");
 const [notice,setNotice]=useState("");
 const [aiPrompt,setAiPrompt]=useState("");
 const [aiText,setAiText]=useState("");
 const [analyticsReport,setAnalyticsReport]=useState<AnalyticsReport|null>(null);
 const [analyticsAdvice,setAnalyticsAdvice]=useState<AnalyticsAdvice|null>(null);
 const [analyticsBusy,setAnalyticsBusy]=useState(false);
 const [agentConversations,setAgentConversations]=useState<AgentConversation[]>([]);
 const [agentConversationId,setAgentConversationId]=useState<number|null>(null);
 const [agentMessages,setAgentMessages]=useState<AgentMessage[]>([]);
 const [agentActions,setAgentActions]=useState<AgentAction[]>([]);
 const [agentPrompt,setAgentPrompt]=useState("");
 const [agentBusy,setAgentBusy]=useState(false);
 const [agentPaused,setAgentPaused]=useState(false);
 const [confirmUnknownAgentPosts,setConfirmUnknownAgentPosts]=useState<Record<number,boolean>>({});
 const [confirmUnknownReplies,setConfirmUnknownReplies]=useState<Record<number,boolean>>({});
 const agentConversationIdRef=useRef<number|null>(null);
 const [accountId,setAccountId]=useState("");
 const [commentsAccountId,setCommentsAccountId]=useState("");
 const [commentPostId,setCommentPostId]=useState("");
 const [replyTarget,setReplyTarget]=useState("");
 const [replyText,setReplyText]=useState("");
 const [text,setText]=useState("");
 const [scheduleAt,setScheduleAt]=useState("");
 const [editingId,setEditingId]=useState<number|null>(null);
 const [view,setView]=useState<"posts"|"calendar">("posts");
 const [loading,setLoading]=useState(true);

 const loadInbox=useCallback(async(page=1,append=false,filter=inboxFilter)=>{
  const query=new URLSearchParams({page:String(page)});
  if(filter==="unread")query.set("unread","true");
  const [data,unread]=await Promise.all([
   api<InboxPage>(`/inbox/?${query.toString()}`),
   api<{count:number}>("/inbox/unread-count/"),
  ]);
  setInbox(previous=>{
   const base=append?previous:[];
   const known=new Set(base.map(item=>item.id));
   return [...base,...data.results.filter(item=>!known.has(item.id))];
  });
  setInboxNextPage(pageFromNext(data.next));
  setInboxUnread(unread.count);
 },[inboxFilter]);

 const refreshInbox=useCallback(async(filter=inboxFilter)=>{
  try{await loadInbox(1,false,filter);}
  catch(err){setError(err instanceof Error?err.message:"Could not refresh the inbox.");}
 },[inboxFilter,loadInbox]);

 const load=useCallback(async()=>{
  setLoading(true);
  setError("");
  try{
   const current=await api<{id:number;email:string}>("/auth/me/");
   setMe(current);
   const [draftData,accountData,mediaData,analyticsData,providerData,analysisStatus,replyStatus,replyPrefs,conversationData,agentControl]=await Promise.all([
    api<Draft[]|{results:Draft[]}>("/drafts/"),
    api<Account[]|{results:Account[]}>("/accounts/"),
    api<MediaAsset[]|{results:MediaAsset[]}>("/media/"),
    api<AnalyticsReport>("/analytics/report/?days=30"),
    api<ProviderStatus[]>("/integrations/providers/"),
    api<AnalysisAvailability>("/inbox/analysis-status/"),
    api<AnalysisAvailability>("/inbox/reply-status/"),
    api<ReplyPreferences>("/inbox/reply-preferences/"),
    api<AgentConversation[]>("/agent/conversations/"),
    api<{paused:boolean}>("/agent/control/"),
   ]);
   setDrafts(rows(draftData));
   setAccounts(rows(accountData));
   setMediaAssets(rows(mediaData));
   setProviders(providerData);
   setAnalysisAvailability(analysisStatus);
   setReplyAvailability(replyStatus);
   setReplyPreferences(replyPrefs);
   setAnalyticsReport(analyticsData);
   setAgentPaused(agentControl.paused);
   const agentHistory=conversationData||[];
   setAgentConversations(agentHistory);
   const selectedAgentConversation=agentHistory.find(item=>item.id===agentConversationIdRef.current)||agentHistory[0];
   agentConversationIdRef.current=selectedAgentConversation?.id??null;
   setAgentConversationId(selectedAgentConversation?.id??null);
   setAgentMessages(selectedAgentConversation?.messages||[]);
   setAgentActions(selectedAgentConversation?.actions||[]);
   await loadInbox();
  }catch(err){
   if(err instanceof ApiError && (err.status===401||err.status===403)){
    setMe(null);
    if(err.status===403 && !/csrf/i.test(err.message)) setError("");
   }else{
    setError(err instanceof Error?err.message:"Could not load dashboard data.");
   }
  }finally{setLoading(false);}
 },[loadInbox]);
 useEffect(()=>{void load()},[load]);
 useEffect(()=>{
  if(!me)return;
  const timer=window.setInterval(()=>{void refreshInbox()},60000);
  return ()=>window.clearInterval(timer);
 },[me,refreshInbox]);
 useEffect(()=>{
  if(!drafts.some(draft=>draft.status==="publishing"))return;
  const timer=window.setInterval(()=>{void load()},3000);
  return ()=>window.clearInterval(timer);
 },[drafts,load]);
 useEffect(()=>{
  const params=new URLSearchParams(window.location.search);
  const result=params.get("integration");
  if(result){
   const platform=params.get("platform")||"social account";
   if(result==="connected")setNotice(`${platform} account connected successfully.`);
   else setError(`${platform} connection was not completed (${result}).`);
   window.history.replaceState({},document.title,window.location.pathname);
  }
 },[]);

 async function login(e:FormEvent){
  e.preventDefault();setError("");setNotice("");
  try{
   await api("/auth/login/",{method:"POST",body:JSON.stringify({email,password})});
   setPassword("");
   await load();
  }catch(err){setError(err instanceof Error?err.message:"Sign-in failed.");}
 }
 async function logout(){
  try{await api("/auth/logout/",{method:"POST"});setMe(null);setDrafts([]);setAccounts([]);setMediaAssets([]);agentConversationIdRef.current=null;setAgentConversations([]);setAgentConversationId(null);setAgentMessages([]);setAgentActions([]);setNotice("Signed out.");}
  catch(err){setError(err instanceof Error?err.message:"Sign out failed.");}
 }
 function changeCrossPostSource(value:string){
  setCrossPostSource(value);
  setCrossPostCaptions(previous=>{
   const next={...previous};
   for(const accountId of crossPostAccountIds){
    if(!crossPostCaptionTouched[accountId])next[accountId]=value;
   }
   return next;
  });
 }
 function toggleCrossPostAccount(accountId:number,selected:boolean){
  setCrossPostAccountIds(previous=>selected
   ?previous.includes(accountId)?previous:[...previous,accountId]
   :previous.filter(id=>id!==accountId));
  if(selected){
   setCrossPostCaptions(previous=>({...previous,[accountId]:crossPostSource}));
   setCrossPostCaptionTouched(previous=>({...previous,[accountId]:false}));
   setCrossPostMedia(previous=>({...previous,[accountId]:previous[accountId]||[]}));
   setCrossPostReviewed(previous=>({...previous,[accountId]:false}));
  }
 }
 function updateCrossPostCaption(accountId:number,value:string){
  setCrossPostCaptions(previous=>({...previous,[accountId]:value}));
  setCrossPostCaptionTouched(previous=>({...previous,[accountId]:true}));
  setCrossPostReviewed(previous=>({...previous,[accountId]:false}));
 }
 async function adaptCrossPostCaption(account:Account){
  if(!crossPostSource.trim()){setError("Write the original content before adapting captions.");return;}
  setAdaptingAccountId(account.id);
  try{
   const result=await api<{available:boolean;draft:string;reason:string}>("/ai/draft/",{
    method:"POST",
    body:JSON.stringify({prompt:crossPostSource,platform:account.platform}),
   });
   if(!result.available){setError(result.reason);return;}
   updateCrossPostCaption(account.id,result.draft);
   setNotice(`Caption adapted for ${account.display_name}. Review it before saving.`);
  }catch(err){setError(err instanceof Error?err.message:"Could not adapt this platform caption.");}
  finally{setAdaptingAccountId(null);}
 }
 async function uploadCampaignMedia(event:ChangeEvent<HTMLInputElement>){
  const file=event.currentTarget.files?.[0];
  event.currentTarget.value="";
  if(!file)return;
  const form=new FormData();
  form.append("file",file);
  setUploadingMedia(true);
  try{
   const asset=await api<MediaAsset>("/media/",{method:"POST",body:form});
   setMediaAssets(previous=>[asset,...previous]);
   setNotice(`${file.name} uploaded. Select it for the platform versions that need it.`);
  }catch(err){setError(err instanceof Error?err.message:"Could not upload this media asset.");}
  finally{setUploadingMedia(false);}
 }
 async function createCrossPost(event:FormEvent){
  event.preventDefault();setError("");setNotice("");
  if(!crossPostSource.trim()){setError("Write the original content first.");return;}
  if(crossPostAccountIds.length===0){setError("Select at least one authorized account.");return;}
  const variants:{account:number;text:string;media:number[];scheduled_for:string|null}[]=[];
  for(const id of crossPostAccountIds){
   const account=accounts.find(item=>item.id===id);
   const caption=(crossPostCaptions[id]||"").trim();
   if(!account||!caption){setError("Every selected account needs a platform-specific caption.");return;}
   if(!crossPostReviewed[id]){setError(`Review the ${account.platform} version before creating it.`);return;}
   let scheduled_for:string|null=null;
   if(crossPostSchedules[id]){
    const date=new Date(crossPostSchedules[id]);
    if(Number.isNaN(date.getTime())||date<=new Date()){
     setError(`Choose a valid future schedule time for ${account.platform}.`);return;
    }
    scheduled_for=date.toISOString();
   }
   variants.push({
    account:id,
    text:caption,
    media:crossPostMedia[id]||[],
    scheduled_for,
   });
  }
  setSavingCrossPost(true);
  try{
   const created=await api<{id:number;platform_posts:Draft[]}>("/contents/",{
    method:"POST",
    body:JSON.stringify({source_text:crossPostSource.trim(),variants}),
   });
   setCrossPostSource("");
   setCrossPostAccountIds([]);
   setCrossPostCaptions({});
   setCrossPostCaptionTouched({});
   setCrossPostMedia({});
   setCrossPostSchedules({});
   setCrossPostReviewed({});
   setNotice(`Created ${created.platform_posts.length} separate platform versions.`);
   await load();
  }catch(err){setError(err instanceof Error?err.message:"Could not create the platform versions.");}
  finally{setSavingCrossPost(false);}
 }
 async function publishCrossPost(contentId:number,versions:Draft[]){
  if(!window.confirm("Queue all eligible platform versions for publication? Each version will publish to its own account."))return;
  const uncertain=versions.filter(draft=>draft.status==="failed"&&(!draft.latest_attempt||!draft.latest_attempt.safe_to_retry));
  const confirmIds=uncertain.map(draft=>draft.id);
  if(uncertain.length>0&&!window.confirm(
   `Some previous results are uncertain (${uncertain.map(item=>`${item.platform}: ${item.account_name}`).join(", ")}). Check those platforms first. Confirm only if none of these versions was published.`,
  ))return;
  try{
   const result=await api<ContentPublishResult>(`/contents/${contentId}/publish/`,{
    method:"POST",
    body:JSON.stringify({confirm_not_published_ids:confirmIds}),
   });
   const blocked=result.variants.filter(item=>!item.queued&&item.status!=="published"&&item.status!=="publishing");
   if(blocked.length>0)setError(blocked.map(item=>item.detail).join(" "));
   else setNotice(`Queued ${result.queued_count} platform version${result.queued_count===1?"":"s"} for publication.`);
   await load();
  }catch(err){setError(err instanceof Error?err.message:"Could not queue the platform versions.");}
 }
 async function generate(){
  setError("");setNotice("");
  try{
   const result=await api<{available:boolean;draft:string;reason:string}>("/ai/draft/",{method:"POST",body:JSON.stringify({prompt:aiPrompt})});
   if(!result.available){setError(result.reason);return;}
   setAiText(result.draft);setText(result.draft);setNotice("AI copy added to the composer; review it before saving.");
  }catch(err){setError(err instanceof Error?err.message:"AI draft failed.");}
 }
 async function runAgentMessage(event:FormEvent){
  event.preventDefault();
  const message=agentPrompt.trim();
  if(!message||agentPaused)return;
  setAgentBusy(true);setError("");setNotice("");
  try{
   const conversationId=agentConversationIdRef.current;
   const result=await api<AgentRunResult>("/agent/run/",{
    method:"POST",
    body:JSON.stringify({message,...(conversationId?{conversation_id:conversationId}:{})}),
   });
   agentConversationIdRef.current=result.conversation_id;
   setAgentConversationId(result.conversation_id);
   setAgentMessages(result.messages);
   setAgentActions(result.actions);
   setAgentPrompt("");
   await load();
  }catch(err){setError(err instanceof Error?err.message:"Agent request failed.");}
  finally{setAgentBusy(false);}
 }
 async function setAgentEmergencyStop(paused:boolean){
  try{
   const control=await api<{paused:boolean}>("/agent/control/",{
    method:"PATCH",body:JSON.stringify({paused}),
   });
   setAgentPaused(control.paused);
   setNotice(control.paused
    ?"Emergency stop enabled. Agent runs and pending action confirmations are blocked."
    :"Agent resumed. Review pending actions before confirming them.");
  }catch(err){setError(err instanceof Error?err.message:"Could not change the agent emergency-stop state.");}
 }
 async function generateAnalyticsRecommendations(){
  setAnalyticsBusy(true);setError("");setAnalyticsAdvice(null);
  try{
   const advice=await api<AnalyticsAdvice>("/analytics/recommendations/",{
    method:"POST",body:JSON.stringify({days:analyticsReport?.period_days||30}),
   });
   setAnalyticsAdvice(advice);
  }catch(err){setError(err instanceof Error?err.message:"Could not generate analytics recommendations.");}
  finally{setAnalyticsBusy(false);}
 }
 function startAgentConversation(){
  agentConversationIdRef.current=null;
  setAgentConversationId(null);
  setAgentMessages([]);
  setAgentActions([]);
  setAgentPrompt("");
 }
 function selectAgentConversation(conversation:AgentConversation){
  agentConversationIdRef.current=conversation.id;
  setAgentConversationId(conversation.id);
  setAgentMessages(conversation.messages);
  setAgentActions(conversation.actions);
 }
 async function deleteAgentConversation(){
  const conversationId=agentConversationIdRef.current;
  if(!conversationId||!window.confirm("Delete this conversation and its pending agent actions?"))return;
  try{
   await api(`/agent/conversations/${conversationId}/`,{method:"DELETE"});
   startAgentConversation();
   setNotice("Agent conversation deleted.");
   await load();
  }catch(err){setError(err instanceof Error?err.message:"Could not delete the agent conversation.");}
 }
 async function resolveAgentAction(action:AgentAction,operation:"confirm"|"cancel"){
  if(operation==="confirm"&&action.requires_not_published_confirmation&&!confirmUnknownAgentPosts[action.id]){
   setError("Verify the platform first, then confirm only if this reply or post was not published.");
   return;
  }
  setError("");setNotice("");
  try{
   await api<AgentAction>(`/agent/actions/${action.id}/${operation}/`,{
    method:"POST",
    body:JSON.stringify({
     confirm:true,
     confirm_not_published:!!confirmUnknownAgentPosts[action.id],
    }),
   });
   setConfirmUnknownAgentPosts(previous=>({...previous,[action.id]:false}));
   setNotice(operation==="confirm"?"Agent action confirmed.":"Agent action cancelled.");
   await load();
  }catch(err){setError(err instanceof Error?err.message:"Could not resolve this agent action.");await load();}
 }
 function resetComposer(){
  setEditingId(null);setText("");setScheduleAt("");
  if(accounts.length)setAccountId(String(accounts[0].id));
 }
 function editDraft(draft:Draft){
  setEditingId(draft.id);setAccountId(String(draft.account));setText(draft.text);
  setScheduleAt(draft.scheduled_for?new Date(draft.scheduled_for).toISOString().slice(0,16):"");
  window.scrollTo({top:0,behavior:"smooth"});
 }
 async function saveDraft(e:FormEvent){
  e.preventDefault();setError("");setNotice("");
  if(!accountId){setError("Create an account entry before composing a post.");return;}
  try{
   const payload={account:Number(accountId),text};
   const saved=await api<Draft>(editingId?`/drafts/${editingId}/`:"/drafts/",{method:editingId?"PATCH":"POST",body:JSON.stringify(payload)});
   if(scheduleAt){
    await api(`/drafts/${saved.id}/schedule/`,{method:"POST",body:JSON.stringify({scheduled_for:new Date(scheduleAt).toISOString()})});
   }
   resetComposer();setNotice(scheduleAt?"Post scheduled.":"Draft saved.");await load();
  }catch(err){setError(err instanceof Error?err.message:"Could not save this draft.");}
 }
 async function scheduleDraft(draft:Draft){
  const value=window.prompt("Enter schedule date and time (local time, e.g. 2026-12-20T14:30):");
  if(!value)return;
  const date=new Date(value);
  if(Number.isNaN(date.getTime())){setError("Enter a valid local date and time.");return;}
  try{
   await api(`/drafts/${draft.id}/schedule/`,{method:"POST",body:JSON.stringify({scheduled_for:date.toISOString()})});
   setNotice("Post scheduled.");await load();
  }catch(err){setError(err instanceof Error?err.message:"Could not schedule post.");}
 }
 async function publishDraft(draft:Draft){
  const uncertain=draft.status==="failed"&&(!draft.latest_attempt||!draft.latest_attempt.safe_to_retry);
  const confirmation=uncertain
   ?"The previous publication result is uncertain. Check the platform first, then confirm only if this post was not published."
   :"Queue this platform version for publication through the official platform API?";
  if(!window.confirm(confirmation))return;
  try{
   const result=await api<{queued:boolean;detail:string}>(`/drafts/${draft.id}/publish/`,{
    method:"POST",
    body:JSON.stringify({confirm_not_published:uncertain}),
   });
   setNotice(result.detail);await load();
  }catch(err){setError(err instanceof Error?err.message:"Publication request failed.");await load();}
 }
 function connectProvider(platform:string){
  window.location.assign(`/api/integrations/${platform}/connect/`);
 }
 async function disconnectAccount(account:Account){
  if(!window.confirm(`Remove local authorization for ${account.display_name}? You may also need to revoke the app in the platform's settings.`))return;
  try{
   await api(`/accounts/${account.id}/disconnect/`,{method:"POST"});
   setNotice(`${account.display_name} authorization removed locally.`);
   await load();
  }catch(err){setError(err instanceof Error?err.message:"Could not disconnect the account.");}
 }
 async function subscribeWebhook(account:Account){
  try{
   await api(`/accounts/${account.id}/subscribe-webhook/`,{method:"POST"});
   setNotice(`Real-time webhook enabled for ${account.display_name}.`);
   await load();
  }catch(err){setError(err instanceof Error?err.message:"Could not enable the webhook; polling remains available where supported.");}
 }
 async function loadComments(){
  const account=accounts.find(item=>item.id===Number(commentsAccountId));
  if(!account){setError("Select a connected account first.");return;}
  if(account.platform!=="x"&&!commentPostId.trim()){setError("Enter the platform post or video ID.");return;}
  setError("");
  try{
   const query=account.platform==="x"?"":`?post_id=${encodeURIComponent(commentPostId.trim())}`;
   const result=await api<{results:SocialComment[]}>(`/accounts/${account.id}/comments/${query}`);
   setComments(result.results);
  }catch(err){setComments([]);setError(err instanceof Error?err.message:"Could not load comments.");}
 }
 async function submitReply(){
  const account=accounts.find(item=>item.id===Number(commentsAccountId));
  if(!account||!replyTarget||!replyText.trim()){setError("Select a comment and enter a reply.");return;}
  try{
   await api(`/accounts/${account.id}/comments/`,{
    method:"POST",
    body:JSON.stringify({post_id:commentPostId.trim(),comment_id:replyTarget,message:replyText.trim()}),
   });
   setReplyText("");setReplyTarget("");setNotice("Reply sent through the platform API.");await loadComments();
  }catch(err){setError(err instanceof Error?err.message:"Could not send this reply.");}
 }
 async function requestInboxSync(){
  setError("");setNotice("");setSyncingInbox(true);
  try{
   await api("/inbox/sync/",{method:"POST"});
   setNotice("Interaction sync queued. The inbox refreshes automatically.");
  }catch(err){setError(err instanceof Error?err.message:"Could not queue an inbox sync.");}
  finally{setSyncingInbox(false);}
 }
 async function requestCommentAnalysis(){
  try{
   await api("/inbox/analyze/",{method:"POST"});
   setNotice("AI analysis queued. Results will appear in the inbox when ready.");
  }catch(err){setError(err instanceof Error?err.message:"Could not queue AI analysis.");}
 }
 async function retryCommentAnalysis(interaction:SocialInteraction){
  try{
   await api(`/inbox/${interaction.id}/analyze/`,{method:"POST"});
   setNotice("Comment analysis queued.");
   await refreshInbox();
  }catch(err){setError(err instanceof Error?err.message:"Could not retry comment analysis.");}
 }
 function updateInboxReply(interactionId:number,replyDraft:ReplyDraft){
  setInbox(previous=>previous.map(item=>item.id===interactionId?{...item,reply_draft:replyDraft}:item));
  setReplyEdits(previous=>({...previous,[interactionId]:replyDraft.text}));
 }
 async function saveReplyPreferences(){
  setSavingReplyPreferences(true);
  try{
   const saved=await api<ReplyPreferences>("/inbox/reply-preferences/",{
    method:"PATCH",body:JSON.stringify(replyPreferences),
   });
   setReplyPreferences(saved);
   setNotice("Reply preferences saved.");
  }catch(err){setError(err instanceof Error?err.message:"Could not save reply preferences.");}
  finally{setSavingReplyPreferences(false);}
 }
 async function generateInboxReply(interaction:SocialInteraction){
  if(interaction.reply_draft&&!window.confirm("Replace the current reply draft with a newly generated reply?"))return;
  setError("");setReplyBusyId(interaction.id);
  try{
   const generated=await api<ReplyDraft>(`/inbox/${interaction.id}/reply/generate/`,{
    method:"POST",body:JSON.stringify({language:replyLanguage.trim()||"auto"}),
   });
   updateInboxReply(interaction.id,generated);
   setConfirmSensitiveReplies(previous=>({...previous,[interaction.id]:false}));
   setNotice("AI reply generated as a draft. Review and approve it before publishing.");
  }catch(err){setError(err instanceof Error?err.message:"Could not generate an AI reply.");}
  finally{setReplyBusyId(null);}
 }
 async function saveInboxReply(interaction:SocialInteraction){
  setReplyBusyId(interaction.id);
  try{
   const saved=await api<ReplyDraft>(`/inbox/${interaction.id}/reply/`,{
    method:"PATCH",
    body:JSON.stringify({text:replyEdits[interaction.id]??interaction.reply_draft?.text??""}),
   });
   updateInboxReply(interaction.id,saved);
   setConfirmSensitiveReplies(previous=>({...previous,[interaction.id]:false}));
   setNotice("Reply saved and safety-checked.");
  }catch(err){setError(err instanceof Error?err.message:"Could not save the reply.");}
  finally{setReplyBusyId(null);}
 }
 async function approveInboxReply(interaction:SocialInteraction){
  const draft=interaction.reply_draft;
  if(!draft)return;
  setReplyBusyId(interaction.id);
  try{
   const approved=await api<ReplyDraft>(`/inbox/${interaction.id}/reply/approve/`,{
    method:"POST",
    body:JSON.stringify({
     confirm_review:!!confirmSensitiveReplies[interaction.id],
     confirm_sensitive:draft.safety_status==="sensitive"&&!!confirmSensitiveReplies[interaction.id],
    }),
   });
   updateInboxReply(interaction.id,approved);
   setNotice("Reply approved. Publish it when you're ready.");
  }catch(err){setError(err instanceof Error?err.message:"Could not approve the reply.");}
  finally{setReplyBusyId(null);}
 }
 async function publishInboxReply(interaction:SocialInteraction){
  const latest=interaction.reply_draft?.latest_attempt;
  const uncertain=!!latest&&latest.status==="unknown"&&!latest.safe_to_retry;
  if(uncertain&&!confirmUnknownReplies[interaction.id]){
   setError("Check the platform and confirm the reply was not published before retrying.");
   return;
  }
  const confirmation=uncertain
   ?"The previous reply outcome is uncertain. Check the platform first; retry only if it was not published."
   :"Publish this approved reply to the connected platform?";
  if(!window.confirm(confirmation))return;
  setReplyBusyId(interaction.id);
  try{
   const published=await api<ReplyDraft>(`/inbox/${interaction.id}/reply/publish/`,{
    method:"POST",
    body:JSON.stringify({confirm_not_published:uncertain}),
   });
   updateInboxReply(interaction.id,published);
   setConfirmUnknownReplies(previous=>({...previous,[interaction.id]:false}));
   setNotice("Approved reply published.");
  }catch(err){setError(err instanceof Error?err.message:"Could not publish the approved reply.");await refreshInbox();}
  finally{setReplyBusyId(null);}
 }
 async function rejectInboxReply(interaction:SocialInteraction){
  setReplyBusyId(interaction.id);
  try{
   const rejected=await api<ReplyDraft>(`/inbox/${interaction.id}/reply/reject/`,{method:"POST"});
   updateInboxReply(interaction.id,rejected);
   setNotice("Reply draft rejected.");
  }catch(err){setError(err instanceof Error?err.message:"Could not reject the reply.");}
  finally{setReplyBusyId(null);}
 }
 async function updateInteractionRead(interaction:SocialInteraction,is_read:boolean){
  try{
   await api(`/inbox/${interaction.id}/read/`,{method:"POST",body:JSON.stringify({is_read})});
   setInbox(previous=>inboxFilter==="unread"&&!is_read
    ?previous.filter(item=>item.id!==interaction.id)
    :previous.map(item=>item.id===interaction.id?{...item,is_read}:item));
   if(interaction.is_read!==is_read)setInboxUnread(previous=>Math.max(0,previous+(is_read?-1:1)));
  }catch(err){setError(err instanceof Error?err.message:"Could not update interaction status.");}
 }
 async function markAllInteractionsRead(){
  try{
   await api("/inbox/read-all/",{method:"POST"});
   setInboxUnread(0);
   setInbox(previous=>inboxFilter==="unread"?[]:previous.map(item=>({...item,is_read:true})));
  }catch(err){setError(err instanceof Error?err.message:"Could not mark inbox items as read.");}
 }
 async function loadMoreInbox(){
  if(!inboxNextPage)return;
  try{await loadInbox(inboxNextPage,true);}
  catch(err){setError(err instanceof Error?err.message:"Could not load older interactions.");}
 }

 const calendar=useMemo(()=>{
  const grouped=new Map<string,Draft[]>();
  for(const item of drafts){
   const key=item.scheduled_for?new Date(item.scheduled_for).toLocaleDateString():"Unscheduled";
   grouped.set(key,[...(grouped.get(key)||[]),item]);
  }
  return [...grouped.entries()].sort(([a],[b])=>a==="Unscheduled"?1:b==="Unscheduled"?-1:new Date(a).getTime()-new Date(b).getTime());
 },[drafts]);
 const audienceChart=(analyticsReport?.comparisons.audience_count||[]).map(item=>({
  name:`${item.account_name} (${item.platform})`,
  value:item.value,
 }));

 if(!me)return <main className="min-h-screen grid place-items-center p-6"><form onSubmit={login} className="w-full max-w-sm rounded-2xl bg-white p-8 shadow-sm">
  <h1 className="text-2xl font-semibold">Social Media Handler</h1><p className="mt-2 text-sm text-slate-500">Single-owner sign in</p>
  <label className="mt-6 block text-sm">Email<input className={inputClass} type="email" autoComplete="username" value={email} onChange={e=>setEmail(e.target.value)} required/></label>
  <label className="mt-4 block text-sm">Password<input className={inputClass} type="password" autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)} required/></label>
  {error&&<p role="alert" className="mt-3 text-sm text-red-700">{error}</p>}
  <button disabled={loading} className="mt-6 w-full rounded-lg bg-slate-900 px-4 py-3 text-white disabled:opacity-50">{loading?"Loading…":"Sign in"}</button>
 </form></main>;

 return <main className="min-h-screen"><header className="flex items-center justify-between border-b bg-white px-6 py-4"><h1 className="font-semibold">Social Media Handler</h1><div className="flex items-center gap-4"><span className="text-sm text-slate-500">{me.email}</span><button onClick={logout} className="text-sm underline">Sign out</button></div></header>
 <div className="mx-auto max-w-6xl space-y-6 p-6">
  {error&&<div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">{error}<button onClick={()=>void load()} className="ml-3 underline">Retry</button></div>}
  {notice&&<div role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">{notice}<button onClick={()=>setNotice("")} className="ml-3 underline">Dismiss</button></div>}
  {loading&&<p className="text-sm text-slate-500">Loading dashboard…</p>}
  <section className="rounded-xl border bg-white p-5">
   <div className="flex flex-wrap items-start justify-between gap-3">
    <div><h2 className="font-semibold">Cross-platform composer</h2><p className="mt-1 text-xs text-slate-500">Start with one idea, then create and review an independent caption, media selection, and schedule for every account.</p></div>
    <span className="rounded-full bg-slate-100 px-3 py-1 text-xs text-slate-600">Platform versions stay separate</span>
   </div>
   <form onSubmit={createCrossPost} className="mt-4 space-y-4">
    <label className="block text-sm">Original content
     <textarea className={`${inputClass} h-24`} maxLength={10000} value={crossPostSource} onChange={e=>changeCrossPostSource(e.target.value)} placeholder="What do you want to share?"/>
    </label>
    <div>
     <h3 className="text-sm font-medium">Choose authorized accounts</h3>
     {accounts.filter(account=>account.configured).length===0
      ?<p className="mt-2 text-xs text-slate-500">Connect an account before creating platform versions.</p>
      :<div className="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">{accounts.filter(account=>account.configured).map(account=><label key={account.id} className="flex items-center gap-2 rounded-lg border p-3 text-sm">
       <input type="checkbox" checked={crossPostAccountIds.includes(account.id)} onChange={e=>toggleCrossPostAccount(account.id,e.target.checked)}/>
       <span>{account.display_name} <span className="text-xs text-slate-500">({account.platform})</span></span>
      </label>)}</div>}
    </div>
    <label className="block text-sm">Upload media to your library
     <input className={`${inputClass} bg-white`} type="file" accept="image/*,video/*" disabled={uploadingMedia} onChange={event=>void uploadCampaignMedia(event)}/>
     <span className="mt-1 block text-xs text-slate-500">{uploadingMedia?"Uploading…":"Assign uploaded assets separately to each platform version."}</span>
    </label>
    {crossPostAccountIds.length>0&&<div className="grid gap-4 xl:grid-cols-2">{crossPostAccountIds.map(id=>{
     const account=accounts.find(item=>item.id===id);
     if(!account)return null;
     const caption=crossPostCaptions[id]||"";
     const selectedMedia=crossPostMedia[id]||[];
     return <article key={id} className="rounded-xl border border-slate-200 p-4">
      <div className="flex flex-wrap items-start justify-between gap-2"><div><h3 className="font-medium">{account.display_name} · {account.platform}</h3><p className="mt-1 text-xs text-slate-500">{platformPublishingNotes[account.platform]||"Check this platform's publishing requirements."}</p></div>
       <button type="button" disabled={!replyAvailability.available||adaptingAccountId===id||!crossPostSource.trim()} onClick={()=>void adaptCrossPostCaption(account)} className="rounded-lg border px-3 py-2 text-xs disabled:opacity-50">{adaptingAccountId===id?"Adapting…":"Adapt with AI"}</button>
      </div>
      <label className="mt-3 block text-sm">Platform-specific caption
       <textarea className={`${inputClass} h-28`} maxLength={10000} value={caption} onChange={e=>updateCrossPostCaption(id,e.target.value)} placeholder={`Write a ${account.platform} version`}/>
      </label>
      {account.platform==="x"&&<p className={`mt-1 text-xs ${caption.length>280?"text-red-700":"text-slate-500"}`}>{caption.length}/280 characters recommended</p>}
      <div className="mt-3 rounded-lg bg-slate-50 p-3">
       <p className="text-xs font-medium text-slate-600">{account.platform} preview</p>
       <p className="mt-2 whitespace-pre-wrap text-sm">{caption||"Your platform caption preview appears here."}</p>
       {selectedMedia.length>0&&<p className="mt-2 text-xs text-slate-500">Media: {mediaAssets.filter(asset=>selectedMedia.includes(asset.id)).map(asset=>asset.filename||asset.file?.split("/").pop()||"Uploaded media").join(", ")}</p>}
      </div>
      <fieldset className="mt-3">
       <legend className="text-sm font-medium">Media for this version</legend>
       {mediaAssets.length===0?<p className="mt-1 text-xs text-slate-500">Upload an image or video to select it here.</p>
        :<div className="mt-2 grid gap-2 sm:grid-cols-2">{mediaAssets.map(asset=><label key={asset.id} className="flex items-center gap-2 rounded border bg-white p-2 text-xs">
         <input type="checkbox" checked={selectedMedia.includes(asset.id)} onChange={e=>{setCrossPostMedia(previous=>({...previous,[id]:e.target.checked?[...selectedMedia,asset.id]:selectedMedia.filter(mediaId=>mediaId!==asset.id)}));setCrossPostReviewed(previous=>({...previous,[id]:false}));}}/>
         <span className="min-w-0 truncate">{asset.filename||asset.file?.split("/").pop()||"Uploaded media"} <span className="text-slate-500">· {asset.content_type||"unknown type"}</span></span>
        </label>)}</div>}
      </fieldset>
      <label className="mt-3 block text-sm">Schedule this version (optional)
       <input className={inputClass} type="datetime-local" value={crossPostSchedules[id]||""} onChange={e=>setCrossPostSchedules(previous=>({...previous,[id]:e.target.value}))}/>
      </label>
      <label className="mt-3 flex items-start gap-2 text-xs text-slate-700">
       <input type="checkbox" className="mt-0.5" checked={!!crossPostReviewed[id]} onChange={e=>setCrossPostReviewed(previous=>({...previous,[id]:e.target.checked}))}/>
       <span>I reviewed this caption and media for {account.platform} and its current API requirements.</span>
      </label>
     </article>;
    })}</div>}
    <button disabled={savingCrossPost||crossPostAccountIds.length===0} className="rounded-lg bg-slate-900 px-4 py-2.5 text-sm text-white disabled:opacity-50">{savingCrossPost?"Creating versions…":"Create platform versions"}</button>
   </form>
  </section>
  <section className="rounded-xl border bg-white p-5">
   <div className="flex flex-wrap items-start justify-between gap-3">
    <div><h2 className="font-semibold">Social media agent</h2><p className="mt-1 text-xs text-slate-500">The agent can inspect your inbox and analytics, classify comments, prepare replies and create post drafts. Publishing and scheduling always wait for your confirmation.</p></div>
    <div className="flex flex-wrap gap-2">
     {agentConversations.length>0&&<select className="rounded-lg border px-3 py-2 text-sm" value={agentConversationId??""} onChange={event=>{
      const conversation=agentConversations.find(item=>item.id===Number(event.target.value));
      if(conversation)selectAgentConversation(conversation);
     }}>
      <option value="" disabled>Select conversation</option>
      {agentConversations.map(conversation=><option key={conversation.id} value={conversation.id}>{conversation.title.slice(0,60)}</option>)}
     </select>}
     <button onClick={startAgentConversation} className="rounded-lg border px-3 py-2 text-sm">New conversation</button>
     <button onClick={()=>void setAgentEmergencyStop(!agentPaused)} className={`rounded-lg border px-3 py-2 text-sm ${agentPaused?"border-emerald-300 text-emerald-800":"border-red-300 text-red-800"}`}>{agentPaused?"Resume agent":"Emergency stop"}</button>
     {agentConversationId&&<button onClick={()=>void deleteAgentConversation()} className="rounded-lg border px-3 py-2 text-sm text-red-700">Delete conversation</button>}
    </div>
   </div>
   {agentPaused&&<p className="mt-3 rounded-lg bg-red-50 p-3 text-sm text-red-800">Emergency stop is active. Agent runs and pending action confirmations are blocked; cancelling actions remains available.</p>}
   <div className="mt-4 max-h-96 space-y-3 overflow-y-auto rounded-lg bg-slate-50 p-3">
    {agentMessages.length===0?<p className="text-sm text-slate-500">Try: “Check my recent comments and identify the important ones that need attention.”</p>
     :agentMessages.map((message,index)=><article key={`${index}-${message.role}`} className={`rounded-lg p-3 text-sm ${message.role==="assistant"?"bg-white":"bg-indigo-50"}`}>
      <p className="mb-1 text-xs font-semibold uppercase text-slate-500">{message.role==="assistant"?"Agent":"You"}</p>
      <p className="whitespace-pre-wrap">{message.content}</p>
      {message.tool_calls&&message.tool_calls.length>0&&<p className="mt-2 text-xs text-slate-500">Tools used: {message.tool_calls.map(call=>call.name).join(", ")}</p>}
     </article>)}
   </div>
   <form onSubmit={runAgentMessage} className="mt-3 flex flex-col gap-2 sm:flex-row">
    <textarea className={`${inputClass} min-h-14 flex-1`} maxLength={2000} value={agentPrompt} onChange={event=>setAgentPrompt(event.target.value)} placeholder="Tell the agent what you need…" disabled={agentBusy||agentPaused}/>
    <button disabled={agentBusy||agentPaused||!agentPrompt.trim()} className="rounded-lg bg-indigo-700 px-4 py-2 text-sm text-white disabled:opacity-50">{agentPaused?"Agent paused":agentBusy?"Working…":"Ask agent"}</button>
   </form>
   <p className="mt-2 text-xs text-slate-500">Conversation history is saved to your account. LangGraph routes work through monitoring, reply, publishing, and analytics specialists. Agent actions are owner-scoped; publishing and scheduling require your separate confirmation.</p>
   {agentActions.length>0&&<div className="mt-5 space-y-3">
    <h3 className="text-sm font-semibold">Agent actions</h3>
    {agentActions.map(action=><article key={action.id} className="rounded-lg border p-3">
     <div className="flex flex-wrap items-center justify-between gap-2">
      <p className="text-sm font-medium">
       {action.tool_name==="publish_post"?"Publish post":action.tool_name==="publish_reply"?"Publish approved reply":action.tool_name==="schedule_post"?"Schedule post":action.tool_name}
       {action.summary.account_name?` · ${action.summary.account_name} (${action.summary.platform})`:""}
      </p>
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
  </section>
  <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
   <div className="space-y-6">
    <section className="rounded-xl border bg-white p-5"><h2 className="font-semibold">Connected accounts</h2>
     <p className="mt-1 text-xs text-slate-500">Authorize through each platform. Your app must have the required API access and scopes.</p>
     {accounts.length===0?<p className="mt-3 text-sm text-slate-500">No social accounts connected.</p>:<ul className="mt-3 space-y-2">{accounts.map(a=><li key={a.id} className="flex items-center justify-between gap-3 rounded-lg border p-3 text-sm"><span>{a.display_name} · {a.platform}</span><span className="flex items-center gap-3"><span className={`text-xs ${a.configured?"text-emerald-700":"text-amber-700"}`}>{a.configured?"Authorized":"Not connected"}</span>{a.configured&&a.webhook_status&&<span className="text-xs text-slate-500">{a.webhook_status==="subscribed"?"Realtime":"Polling only"}</span>}{a.configured&&a.webhook_status==="polling_only"&&<button onClick={()=>void subscribeWebhook(a)} className="text-xs underline">Enable webhook</button>}{a.configured&&<button onClick={()=>void disconnectAccount(a)} className="text-xs underline">Disconnect</button>}</span></li>)}</ul>}
     <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{platforms.map(platform=>{
      const provider=providers.find(item=>item.platform===platform);
      return <div key={platform} className="rounded-lg border p-3">
       <button disabled={!provider?.available} onClick={()=>connectProvider(platform)} className="w-full rounded-lg bg-slate-900 px-3 py-2 text-sm text-white disabled:cursor-not-allowed disabled:bg-slate-300">Connect {provider?.name||platform}</button>
       {!provider?.available&&<p className="mt-2 text-xs text-slate-500">{provider?.detail||"Checking configuration…"}</p>}
      </div>;
     })}</div>
    </section>
    <section className="rounded-xl border bg-white p-5">
     <h2 className="font-semibold">Comments and mentions</h2>
     <p className="mt-1 text-xs text-slate-500">Provider permissions and API availability determine which comments can be read or replied to.</p>
     <div className="mt-3 grid gap-2 sm:grid-cols-2">
      <select className={inputClass} value={commentsAccountId} onChange={e=>{setCommentsAccountId(e.target.value);setComments([]);setReplyTarget("");}}>
       <option value="">Select connected account</option>{accounts.filter(account=>account.configured).map(account=><option key={account.id} value={account.id}>{account.display_name} ({account.platform})</option>)}
      </select>
      {accounts.find(account=>account.id===Number(commentsAccountId))?.platform!=="x"&&<input className={inputClass} value={commentPostId} onChange={e=>setCommentPostId(e.target.value)} placeholder="Post or video ID"/>}
     </div>
     <button onClick={()=>void loadComments()} className="mt-3 rounded-lg border px-3 py-2 text-sm">Load comments</button>
     {comments.length>0&&<ul className="mt-4 space-y-3">{comments.map(comment=><li key={comment.id} className="rounded-lg border p-3 text-sm">
      <p className="whitespace-pre-wrap">{comment.text}</p><p className="mt-1 text-xs text-slate-500">{comment.author}{comment.created_at?` · ${new Date(comment.created_at).toLocaleString()}`:""}</p>
      {comment.metrics&&Object.keys(comment.metrics).length>0&&<p className="mt-1 text-xs text-slate-500">{Object.entries(comment.metrics).map(([key,value])=>`${key.replaceAll("_"," ")}: ${value}`).join(" · ")}</p>}
      <button onClick={()=>setReplyTarget(comment.id)} className="mt-2 text-xs underline">Reply</button>
     </li>)}</ul>}
     {replyTarget&&<div className="mt-3"><label className="block text-sm">Reply<textarea className={`${inputClass} h-20`} value={replyText} onChange={e=>setReplyText(e.target.value)}/></label><button onClick={()=>void submitReply()} className="mt-2 rounded-lg bg-slate-900 px-3 py-2 text-sm text-white">Send reply</button></div>}
    </section>
    <section className="rounded-xl border bg-white p-5"><div className="flex items-center justify-between"><h2 className="font-semibold">Posts</h2><div className="flex gap-2"><button onClick={()=>setView("posts")} className={`rounded px-3 py-1 text-sm ${view==="posts"?"bg-slate-900 text-white":"border"}`}>List</button><button onClick={()=>setView("calendar")} className={`rounded px-3 py-1 text-sm ${view==="calendar"?"bg-slate-900 text-white":"border"}`}>Calendar</button></div></div>
     {view==="calendar"?<div className="mt-4 space-y-4">{calendar.length===0?<p className="text-sm text-slate-500">Nothing scheduled or drafted.</p>:calendar.map(([day,items])=><div key={day}><h3 className="text-sm font-semibold">{day}</h3><ul className="mt-2 space-y-2">{items.map(d=><li key={d.id} className="rounded-lg border p-3 text-sm"><span>{d.text||"Untitled draft"}</span><span className="ml-2 text-xs text-slate-500">· {d.status} · {localDate(d.scheduled_for)}</span></li>)}</ul></div>)}</div>
      :<div className="mt-4 space-y-3">{drafts.length===0?<p className="text-sm text-slate-500">No drafts yet.</p>:drafts.map(d=>{
       const versions=d.content?drafts.filter(item=>item.content===d.content):[];
       const firstVersion=!d.content||versions[0]?.id===d.id;
       const canPublish=d.status!=="publishing"&&d.status!=="published";
       const retryLabel=d.status==="failed"
        ?d.latest_attempt?.safe_to_retry?"Retry failed version":"Verify outcome & retry"
        :"Publish…";
       return <article key={d.id} className="rounded-lg border p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
         <p className="font-medium">{d.account_name} · {d.platform}</p>
         <span className="rounded-full bg-slate-100 px-2 py-1 text-xs capitalize">{d.status}</span>
        </div>
        {d.content&&<p className="mt-1 text-xs text-indigo-700">Platform version in cross-post {d.content}</p>}
        <p className="mt-2 whitespace-pre-wrap text-sm">{d.text||"Untitled draft"}</p>
        <p className="mt-2 text-xs text-slate-500">{localDate(d.scheduled_for)}{d.media.length?` · ${d.media.length} media asset${d.media.length===1?"":"s"}`:""}</p>
        {d.latest_attempt&&<div className={`mt-2 rounded p-2 text-xs ${d.latest_attempt.status==="unknown"?"bg-amber-50 text-amber-900":"bg-slate-50 text-slate-600"}`}>
         <p>Attempt {d.latest_attempt.attempt_number}: {d.latest_attempt.status}{d.latest_attempt.error_code?` · ${d.latest_attempt.error_code}`:""}</p>
         {d.latest_attempt.message&&<p className="mt-1">{d.latest_attempt.message}</p>}
        </div>}
        {d.status==="published"&&d.external_post_id&&<p className="mt-2 text-xs text-emerald-700">Published ID: {d.external_post_id}</p>}
        <div className="mt-3 flex flex-wrap gap-2">
         <button onClick={()=>editDraft(d)} className="rounded border px-3 py-1 text-xs">Edit version</button>
         <button onClick={()=>void scheduleDraft(d)} disabled={d.status==="publishing"||d.status==="published"} className="rounded border px-3 py-1 text-xs disabled:opacity-50">Schedule</button>
         <button onClick={()=>void publishDraft(d)} disabled={!canPublish} className="rounded bg-slate-900 px-3 py-1 text-xs text-white disabled:opacity-50">{retryLabel}</button>
         {d.content&&firstVersion&&<button onClick={()=>void publishCrossPost(d.content!,versions)} className="rounded bg-indigo-700 px-3 py-1 text-xs text-white">Publish all versions</button>}
        </div>
       </article>;
      })}</div>}
    </section>
    <section className="rounded-xl border bg-white p-5">
     <div className="flex flex-wrap items-center justify-between gap-3">
      <div><h2 className="font-semibold">Analytics intelligence</h2><p className="mt-1 text-xs text-slate-500">Account-level provider metrics · last {analyticsReport?.period_days||30} days</p></div>
      <button disabled={analyticsBusy||!Object.keys(analyticsReport?.evidence||{}).length} onClick={()=>void generateAnalyticsRecommendations()} className="rounded-lg border px-3 py-2 text-sm disabled:opacity-50">{analyticsBusy?"Analyzing…":"Generate recommendations"}</button>
     </div>
     {audienceChart.length>0&&<div className="mt-4 h-52"><ResponsiveContainer width="100%" height="100%"><BarChart data={audienceChart}><XAxis dataKey="name"/><YAxis/><Tooltip/><Bar dataKey="value" fill="#334155"/></BarChart></ResponsiveContainer></div>}
     {!analyticsReport?.accounts.some(account=>account.sample_count>0)&&<p className="mt-4 text-sm text-slate-500">No supported account metrics are available yet. Sync metrics for an authorized account.</p>}
     {analyticsReport?.accounts.some(account=>account.sample_count>0)&&<div className="mt-4 space-y-2">{analyticsReport.accounts.filter(account=>account.sample_count>0).map(account=><article key={account.account_id} className="rounded-lg border p-3">
      <p className="text-sm font-medium">{account.account_name} · {account.platform}</p>
      <p className="mt-1 text-xs text-slate-600">{Object.entries(account.metrics).map(([key,value])=>`${key.replaceAll("_"," ")}: ${value}`).join(" · ")||"No normalized metrics returned"}
       {Object.entries(account.changes).map(([key,value])=>` · ${key.replaceAll("_"," ")} change: ${value>=0?"+":""}${value}`).join("")}</p>
      <p className="mt-1 text-xs text-slate-500">{account.sample_count} snapshot{account.sample_count===1?"":"s"}{account.latest_collected_at?` · latest ${new Date(account.latest_collected_at).toLocaleString()}`:""}</p>
     </article>)}</div>}
     {analyticsReport&&<p className="mt-3 rounded bg-amber-50 p-3 text-xs text-amber-900">Post-level engagement and best-performing content are unavailable from the current provider integrations. Account audience counts have platform-specific definitions; no engagement rates or content rankings are inferred.</p>}
     {analyticsAdvice&&<div className="mt-4 rounded-lg bg-indigo-50 p-4">
      <p className="text-sm font-medium">AI recommendations</p><p className="mt-1 text-sm">{analyticsAdvice.summary}</p>
      {analyticsAdvice.recommendations.map((item,index)=><article key={`${item.title}-${index}`} className="mt-3 rounded bg-white p-3">
       <p className="text-sm font-medium">{item.title} <span className="text-xs font-normal text-slate-500">· {item.confidence} confidence</span></p>
       <p className="mt-1 text-sm">{item.detail}</p>
       <p className="mt-2 text-xs text-slate-500">Evidence: {item.evidence_keys.map(key=>{
        const evidence=analyticsReport?.evidence[key];
        return evidence?`${evidence.account} ${evidence.metric.replaceAll("_"," ")}: ${evidence.value}`:key;
       }).join(" · ")}</p>
      </article>)}
     </div>}
    </section>
    <section className="rounded-xl border bg-white p-5">
     <div className="flex flex-wrap items-center justify-between gap-3">
      <div><h2 className="font-semibold">Unified inbox</h2><p className="mt-1 text-xs text-slate-500">{inboxUnread} unread · Meta webhooks and scheduled provider polling where supported.</p></div>
      <div className="flex flex-wrap gap-2">
       <button onClick={()=>void requestInboxSync()} disabled={syncingInbox} className="rounded-lg bg-slate-900 px-3 py-2 text-sm text-white disabled:opacity-50">{syncingInbox?"Queueing…":"Sync now"}</button>
       <button onClick={()=>void requestCommentAnalysis()} disabled={!analysisAvailability.available} className="rounded-lg border px-3 py-2 text-sm disabled:opacity-50">Analyze pending</button>
       <button onClick={()=>void refreshInbox()} className="rounded-lg border px-3 py-2 text-sm">Refresh</button>
       <button onClick={()=>void markAllInteractionsRead()} disabled={inboxUnread===0} className="rounded-lg border px-3 py-2 text-sm disabled:opacity-50">Mark all read</button>
      </div>
     </div>
     <p className="mt-2 text-xs text-slate-500">{analysisAvailability.available?"AI analysis is enabled. Comment text is sent to Gemini for classification only; no replies or moderation actions are automated.":analysisAvailability.detail}</p>
     <div className="mt-4 max-w-xs">
      <label className="block text-xs text-slate-600">Reply language
       <input className={inputClass} value={replyLanguage} onChange={e=>setReplyLanguage(e.target.value)} placeholder="auto (match comment)"/>
      </label>
      <p className="mt-1 text-xs text-slate-500">{replyAvailability.available?"AI replies are drafts only. Publishing always requires your approval.":replyAvailability.detail}</p>
     </div>
     <div className="mt-4 flex gap-2">
      <button onClick={()=>{setInboxFilter("all");void refreshInbox("all")}} className={`rounded px-3 py-1 text-xs ${inboxFilter==="all"?"bg-slate-900 text-white":"border"}`}>All</button>
      <button onClick={()=>{setInboxFilter("unread");void refreshInbox("unread")}} className={`rounded px-3 py-1 text-xs ${inboxFilter==="unread"?"bg-slate-900 text-white":"border"}`}>Unread</button>
     </div>
     {inbox.length===0?<p className="mt-4 text-sm text-slate-500">No interactions have been collected yet. Connect eligible accounts and sync published posts.</p>
      :<ul className="mt-4 space-y-3">{inbox.map(item=><li key={item.id} className={`rounded-lg border p-3 text-sm ${item.is_read?"":"border-l-4 border-l-blue-600"}`}>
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
        <div className="flex flex-wrap items-center justify-between gap-2">
         <p className="font-semibold text-indigo-950">AI reply assistant</p>
         {item.reply_draft&&<span className="rounded-full bg-white px-2 py-1 text-xs capitalize text-slate-600">{item.reply_draft.status}</span>}
        </div>
        {item.reply_draft&&<div className="mt-2 text-xs">
         <p>Language: {item.reply_draft.language} · Safety: <span className="font-medium capitalize">{item.reply_draft.safety_status}</span></p>
         {item.reply_draft.safety_reason&&<p className="mt-1 text-amber-800">{item.reply_draft.safety_reason}</p>}
         {item.reply_draft.latest_attempt&&<p className={`mt-1 ${item.reply_draft.latest_attempt.status==="unknown"?"text-amber-800":"text-slate-500"}`}>Publication attempt {item.reply_draft.latest_attempt.attempt_number}: {item.reply_draft.latest_attempt.status}{item.reply_draft.latest_attempt.error_code?` · ${item.reply_draft.latest_attempt.error_code}`:""}{item.reply_draft.latest_attempt.message?` · ${item.reply_draft.latest_attempt.message}`:""}</p>}
        </div>}
        {item.reply_draft&&item.reply_draft.status!=="published"&&item.reply_draft.status!=="publishing"&&<label className="mt-2 block text-xs text-slate-600">Edit the suggested reply
         <textarea className={`${inputClass} h-24 bg-white`} value={replyEdits[item.id]??item.reply_draft.text} onChange={e=>{setReplyEdits(previous=>({...previous,[item.id]:e.target.value}));setConfirmSensitiveReplies(previous=>({...previous,[item.id]:false}));}}/>
        </label>}
        {item.reply_draft?.status==="published"&&<p className="mt-2 text-xs text-emerald-800">Published to {item.platform}{item.reply_draft.external_reply_id?` · Reply ID ${item.reply_draft.external_reply_id}`:""}.</p>}
        {item.reply_draft?.status==="publishing"&&<p className="mt-2 text-xs text-amber-800">Reply publication is in progress. Editing and retrying are disabled.</p>}
        {item.reply_draft?.latest_attempt?.status==="unknown"&&!item.reply_draft.latest_attempt.safe_to_retry&&<label className="mt-3 flex items-start gap-2 text-xs text-amber-900">
         <input type="checkbox" className="mt-0.5" checked={!!confirmUnknownReplies[item.id]} onChange={e=>setConfirmUnknownReplies(previous=>({...previous,[item.id]:e.target.checked}))}/>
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
         <input type="checkbox" className="mt-0.5" checked={!!confirmSensitiveReplies[item.id]} onChange={e=>setConfirmSensitiveReplies(previous=>({...previous,[item.id]:e.target.checked}))}/>
         <span>{item.reply_draft.safety_status==="sensitive"?"I reviewed this sensitive reply and explicitly approve it for publication.":"I reviewed this reply and approve it for publication."}{item.reply_draft.safety_status==="inappropriate"&&<span className="block text-red-700">This reply is flagged as inappropriate and cannot be approved.</span>}</span>
        </label>}
       </div>}
       <button onClick={()=>void updateInteractionRead(item,!item.is_read)} className="mt-2 text-xs underline">{item.is_read?"Mark unread":"Mark read"}</button>
      </li>)}</ul>}
     {inboxNextPage&&<button onClick={()=>void loadMoreInbox()} className="mt-4 rounded-lg border px-3 py-2 text-sm">Load older interactions</button>}
     <p className="mt-4 text-xs text-slate-500">Polling covers X mentions and comments on up to 25 recent posts published from this app. TikTok comments and provider features unavailable to your approved scopes are not collected. AI classifications are suggestions, not moderation or reply actions.</p>
    </section>
   </div>
   <aside className="space-y-6">
    <form onSubmit={saveDraft} className="rounded-xl border bg-white p-5"><div className="flex items-center justify-between"><h2 className="font-semibold">{editingId?"Edit post":"Compose post"}</h2>{editingId&&<button type="button" onClick={resetComposer} className="text-xs underline">Cancel</button>}</div>
     <label className="mt-4 block text-sm">Account<select className={inputClass} value={accountId} onChange={e=>setAccountId(e.target.value)} required><option value="">Select account</option>{accounts.map(a=><option key={a.id} value={a.id}>{a.display_name} ({a.platform})</option>)}</select></label>
     <label className="mt-4 block text-sm">Post text<textarea className={`${inputClass} h-32`} value={text} onChange={e=>setText(e.target.value)} required/></label>
     <label className="mt-4 block text-sm">Schedule time (optional)<input className={inputClass} type="datetime-local" value={scheduleAt} onChange={e=>setScheduleAt(e.target.value)}/></label>
     <button className="mt-4 w-full rounded-lg bg-slate-900 px-4 py-2 text-sm text-white">{scheduleAt?"Save and schedule":"Save draft"}</button>
    </form>
    <div className="rounded-xl border bg-white p-5"><h2 className="font-semibold">Gemini draft assistant</h2><textarea className={`${inputClass} h-28`} placeholder="Describe the post…" value={aiPrompt} onChange={e=>setAiPrompt(e.target.value)}/><button onClick={()=>void generate()} className="mt-3 w-full rounded-lg border px-4 py-2 text-sm">Generate into composer</button>{aiText&&<p className="mt-4 rounded-lg bg-slate-50 p-3 text-sm">{aiText}</p>}<p className="mt-3 text-xs text-slate-500">Requires GEMINI_API_KEY. Generated copy remains a draft until saved and explicitly published/scheduled.</p></div>
    <div className="rounded-xl border bg-white p-5">
     <h2 className="font-semibold">Reply assistant preferences</h2>
     <label className="mt-3 block text-sm">Preferred communication style
      <textarea className={`${inputClass} h-20`} maxLength={2000} value={replyPreferences.communication_style} onChange={e=>setReplyPreferences(previous=>({...previous,communication_style:e.target.value}))}/>
     </label>
     <label className="mt-3 block text-sm">Business or project knowledge
      <textarea className={`${inputClass} h-28`} maxLength={10000} value={replyPreferences.business_knowledge} onChange={e=>setReplyPreferences(previous=>({...previous,business_knowledge:e.target.value}))} placeholder="Facts the assistant may use when answering questions"/>
     </label>
     <button disabled={savingReplyPreferences} onClick={()=>void saveReplyPreferences()} className="mt-3 w-full rounded-lg border px-4 py-2 text-sm disabled:opacity-50">{savingReplyPreferences?"Saving…":"Save preferences"}</button>
     <p className="mt-3 text-xs text-slate-500">For reply generation, the comment, your style, and this knowledge are sent to Gemini. Avoid adding secrets or private personal data. Generated replies are never published automatically.</p>
    </div>
   </aside>
  </div>
 </div>
 </main>;
}
