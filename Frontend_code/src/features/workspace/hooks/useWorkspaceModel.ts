"use client";
import {
 ChangeEvent,FormEvent,useCallback,useEffect,useMemo,useRef,useState,
} from "react";
import {ApiError} from "@/shared/api/client";
import {
 disconnectAccount as disconnectConnectedAccount,getAccounts,getAccountComments,sendAccountCommentReply,
 subscribeAccountWebhook,
} from "@/features/accounts/api/accounts";
import {
 deleteAgentConversation as deleteAgentConversationApi,getAgentConversations,getAgentControl,
 resolveAgentAction as resolveAgentActionApi,runAgent as runAgentApi,updateAgentControl,
} from "@/features/agent/api/agent";
import {getAnalyticsRecommendations,getAnalyticsReport,syncAnalyticsViews} from "@/features/analytics/api/analytics";
import {
 analyzeInteraction,analyzePendingInteractions,approveInteractionReply,generateInteractionReply,
 getInboxPage,getInteractionAnalysisAvailability,getReplyAssistantAvailability,getReplyPreferences,
 getUnreadInteractionCount,markInteractionsRead,publishInteractionReply,rejectInteractionReply,
 saveReplyPreferences as saveReplyPreferencesApi,setInteractionRead,syncInbox,updateInteractionReply,
} from "@/features/inbox/api/inbox";
import {
 createContent as createContentApi,generateCopy,getMediaAssets,getPublishingCapabilities,publishContent as publishContentApi,
 uploadMedia,
} from "@/features/create/api/create";
import {
 getDrafts, publishDraft as publishDraftApi,saveDraft as saveDraftApi,scheduleDraft as scheduleDraftApi,
} from "@/features/posts/api/posts";
import {
 getCurrentUser,getProviderStatuses,signIn,signOut,
} from "@/features/workspace/api/session";
import {useInboxPolling} from "@/features/inbox/hooks/useInboxPolling";
import {usePublishingStatusRefresh} from "@/features/posts/hooks/usePublishingStatusRefresh";
import type {
 Account,AgentAction,AgentConversation,AgentMessage,AnalyticsAdvice,AnalyticsReport,
 AnalysisAvailability,Draft,MediaAsset,ProviderStatus,PublishingCapability,PublishingFormat,ReplyDraft,
 ReplyPreferences,SocialComment,SocialInteraction,
} from "@/shared/types/workspace";

function rows<T>(data:T[]|{results:T[]}):T[]{return Array.isArray(data)?data:data.results||[]}
function pageFromNext(next:string|null):number|null{
 if(!next)return null;
 const page=Number(new URL(next,window.location.origin).searchParams.get("page"));
 return Number.isInteger(page)&&page>1?page:null;
}
function mediaValidationError(
 capability:PublishingCapability["formats"][number],
 assets:MediaAsset[],
 requireMedia:boolean,
):string|null{
 if(requireMedia&&capability.media_required&&!assets.length){
  return `${capability.label} requires media. ${capability.detail}`;
 }
 if(assets.length>capability.max_media){
  return `${capability.label} supports at most ${capability.max_media} media item(s). ${capability.detail}`;
 }
 const unsupported=assets.some(asset=>{
  const mime=asset.content_type.toLowerCase();
  const type:"image"|"video"|"unsupported"=mime.startsWith("image/")?"image":mime.startsWith("video/")?"video":"unsupported";
  if(type==="unsupported")return true;
  return !capability.media_types.includes(type);
 });
 return unsupported?`${capability.label} does not accept the selected media. ${capability.detail}`:null;
}

export function useWorkspaceModel(){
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
 const [crossPostFormats,setCrossPostFormats]=useState<Record<number,PublishingFormat>>({});
 const [crossPostSchedules,setCrossPostSchedules]=useState<Record<number,string>>({});
 const [crossPostReviewed,setCrossPostReviewed]=useState<Record<number,boolean>>({});
 const [savingCrossPost,setSavingCrossPost]=useState(false);
 const [generatingGemini,setGeneratingGemini]=useState(false);
 const [uploadingMedia,setUploadingMedia]=useState(false);
 const [adaptingAccountId,setAdaptingAccountId]=useState<number|null>(null);
 const [providers,setProviders]=useState<ProviderStatus[]>([]);
 const [publishingCapabilities,setPublishingCapabilities]=useState<PublishingCapability[]>([]);
 const [analysisAvailability,setAnalysisAvailability]=useState<AnalysisAvailability>({available:false,detail:"Checking AI configuration…"});
 const [replyAvailability,setReplyAvailability]=useState<AnalysisAvailability>({available:false,detail:"Checking reply assistant…"});
 const [replyPreferences,setReplyPreferences]=useState<ReplyPreferences>({communication_style:"Friendly, clear, helpful, and concise.",business_knowledge:""});
 const [replyLanguage,setReplyLanguage]=useState("auto");
 const [replyEdits,setReplyEdits]=useState<Record<number,string>>({});
 const [replyBusyId,setReplyBusyId]=useState<number|null>(null);
 const [savingReplyPreferences,setSavingReplyPreferences]=useState(false);
 const [confirmSensitiveReplies,setConfirmSensitiveReplies]=useState<Record<number,boolean>>({});
 const [comments,setComments]=useState<SocialComment[]>([]);
 const [commentsNextCursor,setCommentsNextCursor]=useState<string|null>(null);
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
 const [quickContentFormat,setQuickContentFormat]=useState<PublishingFormat>("feed");
 const [quickMediaIds,setQuickMediaIds]=useState<number[]>([]);
 const [publishingQuickDraft,setPublishingQuickDraft]=useState(false);
 const [view,setView]=useState<"posts"|"calendar">("posts");
 const [loading,setLoading]=useState(true);

 const loadInbox=useCallback(async(page=1,append=false,filter=inboxFilter)=>{
  const [data,unread]=await Promise.all([
   getInboxPage(page,filter),
   getUnreadInteractionCount(),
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
   const current=await getCurrentUser();
   setMe(current);
   const [draftData,accountData,mediaData,analyticsData,providerData,formatData,analysisStatus,replyStatus,replyPrefs,conversationData,agentControl]=await Promise.all([
    getDrafts(),
    getAccounts(),
    getMediaAssets(),
    getAnalyticsReport(),
    getProviderStatuses(),
    getPublishingCapabilities(),
    getInteractionAnalysisAvailability(),
    getReplyAssistantAvailability(),
    getReplyPreferences(),
    getAgentConversations(),
    getAgentControl(),
   ]);
   setDrafts(rows(draftData));
   setAccounts(rows(accountData));
   setMediaAssets(rows(mediaData));
   setProviders(providerData);
   setPublishingCapabilities(formatData);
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
 useInboxPolling(Boolean(me),refreshInbox);
 usePublishingStatusRefresh(drafts,load);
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
 const quickAccount=accounts.find(account=>String(account.id)===accountId);
 const quickPlatformCapability=publishingCapabilities.find(item=>item.platform===quickAccount?.platform);
 const quickFormats=quickPlatformCapability?.formats||[];
 const quickCapability=quickFormats.find(item=>item.format===quickContentFormat);

 async function login(e:FormEvent){
  e.preventDefault();setError("");setNotice("");
  try{
   await signIn(email,password);
   setPassword("");
   await load();
  }catch(err){setError(err instanceof Error?err.message:"Sign-in failed.");}
 }
 async function logout(){
  try{await signOut();setMe(null);setDrafts([]);setAccounts([]);setMediaAssets([]);agentConversationIdRef.current=null;setAgentConversations([]);setAgentConversationId(null);setAgentMessages([]);setAgentActions([]);setNotice("Signed out.");}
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
  setCrossPostReviewed(previous=>Object.fromEntries(
   crossPostAccountIds.map(id=>[id,false]),
  ));
 }
 function toggleCrossPostAccount(accountId:number,selected:boolean){
  setCrossPostAccountIds(previous=>selected
   ?previous.includes(accountId)?previous:[...previous,accountId]
   :previous.filter(id=>id!==accountId));
  if(selected){
   setCrossPostCaptions(previous=>({...previous,[accountId]:crossPostSource}));
   setCrossPostCaptionTouched(previous=>({...previous,[accountId]:false}));
   setCrossPostMedia(previous=>({...previous,[accountId]:previous[accountId]||[]}));
   setCrossPostFormats(previous=>({...previous,[accountId]:previous[accountId]||"feed"}));
   setCrossPostReviewed(previous=>({...previous,[accountId]:false}));
  }
 }
 function updateCrossPostCaption(accountId:number,value:string){
  setCrossPostCaptions(previous=>({...previous,[accountId]:value}));
  setCrossPostCaptionTouched(previous=>({...previous,[accountId]:true}));
  setCrossPostReviewed(previous=>({...previous,[accountId]:false}));
 }
 function updateCrossPostFormat(accountId:number,value:PublishingFormat){
  setCrossPostFormats(previous=>({...previous,[accountId]:value}));
  setCrossPostReviewed(previous=>({...previous,[accountId]:false}));
 }
 async function adaptCrossPostCaption(account:Account){
  if(!crossPostSource.trim()){setError("Write the original content before adapting captions.");return;}
  setAdaptingAccountId(account.id);
  try{
   const result=await generateCopy(crossPostSource,account.platform);
   if(!result.available){setError(result.reason);return;}
   updateCrossPostCaption(account.id,result.draft);
   setNotice(`Caption adapted for ${account.display_name}. Review it before saving.`);
  }catch(err){setError(err instanceof Error?err.message:"Could not adapt this platform caption.");}
  finally{setAdaptingAccountId(null);}
 }
 async function uploadMediaFile(
  file:File,
  onUploaded?:(asset:MediaAsset)=>void,
 ):Promise<boolean>{
  const form=new FormData();
  form.append("file",file);
  setUploadingMedia(true);
  try{
   const asset=await uploadMedia(form);
   setMediaAssets(previous=>[asset,...previous]);
   onUploaded?.(asset);
   setNotice(`${file.name} uploaded. Select it for the platform versions that need it.`);
   return true;
  }catch(err){setError(err instanceof Error?err.message:"Could not upload this media asset.");return false;}
  finally{setUploadingMedia(false);}
 }
 async function uploadCampaignMedia(
  event:ChangeEvent<HTMLInputElement>,
  onUploaded?:(asset:MediaAsset)=>void,
 ){
  const file=event.currentTarget.files?.[0];
  event.currentTarget.value="";
  if(!file)return;
  await uploadMediaFile(file,onUploaded);
 }
 function changeQuickAccount(value:string){
  setAccountId(value);
  setQuickContentFormat("feed");
  setQuickMediaIds([]);
 }
 function updateQuickFormat(format:PublishingFormat){
  const capability=publishingCapabilities.find(item=>item.platform===accounts.find(account=>String(account.id)===accountId)?.platform)
   ?.formats.find(item=>item.format===format);
  setQuickContentFormat(format);
  if(!capability){setQuickMediaIds([]);return;}
  setQuickMediaIds(previous=>mediaAssets
   .filter(asset=>previous.includes(asset.id))
   .filter(asset=>{
    const type:"image"|"video"|"unsupported"=asset.content_type.toLowerCase().startsWith("image/")
     ?"image":asset.content_type.toLowerCase().startsWith("video/")?"video":"unsupported";
    if(type==="unsupported")return false;
    return capability.media_types.includes(type);
   })
   .slice(0,capability.max_media)
   .map(asset=>asset.id));
 }
 function toggleQuickMedia(mediaId:number,selected:boolean){
  setQuickMediaIds(previous=>selected
   ?previous.includes(mediaId)?previous:quickCapability&&previous.length<quickCapability.max_media?[...previous,mediaId]:previous
   :previous.filter(id=>id!==mediaId));
 }
 async function createCrossPost(publishNow=false){
  setError("");setNotice("");
  if(!crossPostSource.trim()){setError("Write the original content first.");return;}
  if(crossPostAccountIds.length===0){setError("Select at least one authorized account.");return;}
  if(publishNow&&crossPostAccountIds.some(id=>Boolean(crossPostSchedules[id]))){
   setError("Clear the per-platform schedule times before publishing immediately. To keep those times, save the versions as scheduled drafts.");
   return;
  }
  const variants:{account:number;text:string;content_format:PublishingFormat;media:number[];scheduled_for:string|null}[]=[];
  for(const id of crossPostAccountIds){
   const account=accounts.find(item=>item.id===id);
   const caption=(crossPostCaptions[id]||"").trim();
   const contentFormat=crossPostFormats[id]||"feed";
   const capability=publishingCapabilities.find(item=>item.platform===account?.platform)
    ?.formats.find(item=>item.format===contentFormat);
   if(!account||(!caption&&contentFormat!=="story")){setError("Every selected account needs a platform-specific caption.");return;}
   if(!capability){setError(`${account.platform} does not support ${contentFormat} publishing through this app.`);return;}
   if(!crossPostReviewed[id]){setError(`Review the ${account.platform} version before creating it.`);return;}
   const selectedAssets=mediaAssets.filter(asset=>(crossPostMedia[id]||[]).includes(asset.id));
   const mediaError=mediaValidationError(capability,selectedAssets,publishNow||Boolean(crossPostSchedules[id]));
   if(mediaError){setError(`${account.platform}: ${mediaError}`);return;}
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
    content_format:contentFormat,
    media:crossPostMedia[id]||[],
    scheduled_for,
   });
  }
  if(publishNow&&!window.confirm("Create these reviewed versions and queue them for publication through each connected platform now?")){
   return;
  }
  setSavingCrossPost(true);
  let createdContentId:number|null=null;
  let createdVersionCount=0;
  try{
   const created=await createContentApi(crossPostSource.trim(),variants);
   createdContentId=created.id;
   createdVersionCount=created.platform_posts.length;
   setCrossPostSource("");
   setCrossPostAccountIds([]);
   setCrossPostCaptions({});
   setCrossPostCaptionTouched({});
   setCrossPostMedia({});
   setCrossPostFormats({});
   setCrossPostSchedules({});
   setCrossPostReviewed({});
   if(publishNow){
    const result=await publishContentApi(created.id);
    const blocked=result.variants.filter(item=>!item.queued&&item.status!=="published"&&item.status!=="publishing");
    let publishError:string|null=null;
    if(blocked.length>0){
     publishError=`Saved ${createdVersionCount} version${createdVersionCount===1?"":"s"}; ${result.queued_count} queued. ${blocked.map(item=>item.detail).join(" ")}`;
    }else if(result.queued_count>0){
     setNotice(`Created and queued ${result.queued_count} version${result.queued_count===1?"":"s"}. Follow publishing status in Posts.`);
    }else{
     setNotice("Created the versions. None needed publishing; check Posts for their current status.");
    }
    await load();
    if(publishError)setError(publishError);
   }else{
    setNotice(`Saved ${created.platform_posts.length} platform version${created.platform_posts.length===1?"":"s"}. Review their status in Posts.`);
    await load();
   }
   document.getElementById("posts")?.scrollIntoView({behavior:"smooth",block:"start"});
  }catch(err){
   const detail=err instanceof Error?err.message:"Could not create the platform versions.";
   if(createdContentId){
    await load();
    setError(publishNow
     ?`Saved ${createdVersionCount} version${createdVersionCount===1?"":"s"}, but could not queue publication: ${detail}`
     :`Saved ${createdVersionCount} version${createdVersionCount===1?"":"s"}, but the dashboard could not refresh: ${detail}`);
   }else{
    setError(detail);
   }
  }finally{setSavingCrossPost(false);}
 }
 async function publishCrossPost(contentId:number,versions:Draft[]){
  if(!window.confirm("Queue all eligible platform versions for publication? Each version will publish to its own account."))return;
  const uncertain=versions.filter(draft=>draft.status==="failed"&&(!draft.latest_attempt||!draft.latest_attempt.safe_to_retry));
  const confirmIds=uncertain.map(draft=>draft.id);
  if(uncertain.length>0&&!window.confirm(
   `Some previous results are uncertain (${uncertain.map(item=>`${item.platform}: ${item.account_name}`).join(", ")}). Check those platforms first. Confirm only if none of these versions was published.`,
  ))return;
  try{
   const result=await publishContentApi(contentId,confirmIds);
   const blocked=result.variants.filter(item=>!item.queued&&item.status!=="published"&&item.status!=="publishing");
   const publishError=blocked.length>0?blocked.map(item=>item.detail).join(" "):"";
   if(!publishError){
    setNotice(result.queued_count
     ?`Queued ${result.queued_count} platform version${result.queued_count===1?"":"s"} for publication.`
     :"No platform versions needed queuing.");
   }
   await load();
   if(publishError)setError(publishError);
  }catch(err){setError(err instanceof Error?err.message:"Could not queue the platform versions.");}
 }
 async function generate(){
  const prompt=aiPrompt.trim();
  if(!prompt){setError("Describe the content you want Gemini to write.");return;}
  setError("");setNotice("");setGeneratingGemini(true);
  try{
   const result=await generateCopy(prompt);
   if(!result.available){setError(result.reason);return;}
   setAiText(result.draft);
   changeCrossPostSource(result.draft);
   setText(result.draft);
   setNotice("Gemini created a draft. Review and edit the copy before saving or publishing.");
  }catch(err){setError(err instanceof Error?err.message:"AI draft failed.");}
  finally{setGeneratingGemini(false);}
 }
 async function runAgentMessage(event:FormEvent){
  event.preventDefault();
  const message=agentPrompt.trim();
  if(!message||agentPaused)return;
  setAgentBusy(true);setError("");setNotice("");
  try{
   const conversationId=agentConversationIdRef.current;
   const result=await runAgentApi(message,conversationId);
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
   const control=await updateAgentControl(paused);
   setAgentPaused(control.paused);
   setNotice(control.paused
    ?"Emergency stop enabled. Agent runs and pending action confirmations are blocked."
    :"Agent resumed. Review pending actions before confirming them.");
  }catch(err){setError(err instanceof Error?err.message:"Could not change the agent emergency-stop state.");}
 }
 async function generateAnalyticsRecommendations(){
  setAnalyticsBusy(true);setError("");setAnalyticsAdvice(null);
  try{
   const advice=await getAnalyticsRecommendations(analyticsReport?.period_days||30);
   setAnalyticsAdvice(advice);
  }catch(err){setError(err instanceof Error?err.message:"Could not generate analytics recommendations.");}
  finally{setAnalyticsBusy(false);}
 }
 async function loadAnalyticsReport(days:number){
  setAnalyticsBusy(true);setError("");
  try{
   const report=await getAnalyticsReport(days);
   setAnalyticsReport(report);
   setAnalyticsAdvice(null);
  }catch(err){setError(err instanceof Error?err.message:"Could not refresh analytics.");}
  finally{setAnalyticsBusy(false);}
 }
 async function requestAnalyticsSync(){
  setAnalyticsBusy(true);setError("");
  try{
   const result=await syncAnalyticsViews();
   setNotice(`View analytics sync queued (${result.task_id}). Reload the report after collection completes.`);
  }catch(err){setError(err instanceof Error?err.message:"Could not queue analytics sync.");}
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
   await deleteAgentConversationApi(conversationId);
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
   await resolveAgentActionApi(
    action.id,
    operation,
    !!confirmUnknownAgentPosts[action.id],
   );
   setConfirmUnknownAgentPosts(previous=>({...previous,[action.id]:false}));
   setNotice(operation==="confirm"?"Agent action confirmed.":"Agent action cancelled.");
   await load();
  }catch(err){setError(err instanceof Error?err.message:"Could not resolve this agent action.");await load();}
 }
 function resetComposer(){
  setEditingId(null);setText("");setScheduleAt("");setQuickContentFormat("feed");setQuickMediaIds([]);
  const firstAuthorizedAccount=accounts.find(account=>account.configured);
  setAccountId(firstAuthorizedAccount?String(firstAuthorizedAccount.id):"");
 }
 function editDraft(draft:Draft){
  setEditingId(draft.id);setAccountId(String(draft.account));setText(draft.text);
  setQuickContentFormat(draft.content_format);setQuickMediaIds(draft.media);
  setScheduleAt(draft.scheduled_for?new Date(draft.scheduled_for).toISOString().slice(0,16):"");
  window.scrollTo({top:0,behavior:"smooth"});
 }
 async function saveDraft(e:FormEvent){
  e.preventDefault();setError("");setNotice("");
  if(!accountId){setError("Create an account entry before composing a post.");return;}
  const account=accounts.find(item=>String(item.id)===accountId);
  const capability=publishingCapabilities.find(item=>item.platform===account?.platform)
   ?.formats.find(item=>item.format===quickContentFormat);
  if(!account||!capability){setError("Select an account with an available publishing format.");return;}
  const selectedAssets=mediaAssets.filter(asset=>quickMediaIds.includes(asset.id));
  const mediaError=mediaValidationError(capability,selectedAssets,Boolean(scheduleAt));
  if(mediaError){setError(mediaError);return;}
  let scheduledDate:Date|null=null;
  if(scheduleAt){
   scheduledDate=new Date(scheduleAt);
   if(Number.isNaN(scheduledDate.getTime())||scheduledDate<=new Date()){
    setError("Choose a valid future schedule time.");
    return;
   }
  }
  try{
   const payload={account:Number(accountId),text,content_format:quickContentFormat,media:quickMediaIds};
   const saved=await saveDraftApi(editingId,payload);
   if(scheduledDate)await scheduleDraftApi(saved.id,scheduledDate.toISOString());
   resetComposer();setNotice(scheduleAt?"Post scheduled.":"Draft saved.");await load();
  }catch(err){setError(err instanceof Error?err.message:"Could not save this draft.");}
 }
 async function publishQuickDraftNow(){
  setError("");setNotice("");
  if(!accountId){setError("Select an account before publishing.");return;}
  if(editingId){setError("Publish an existing draft from Posts so its current publishing status can be checked first.");return;}
  if(scheduleAt){setError("Clear the schedule time before publishing immediately.");return;}
  const account=accounts.find(item=>String(item.id)===accountId);
  const capability=publishingCapabilities.find(item=>item.platform===account?.platform)
   ?.formats.find(item=>item.format===quickContentFormat);
  if(!account||!capability){setError("Select an account with an available publishing format.");return;}
  if(!account.configured){setError("Reconnect this account before publishing.");return;}
  const selectedAssets=mediaAssets.filter(asset=>quickMediaIds.includes(asset.id));
  const mediaError=mediaValidationError(capability,selectedAssets,true);
  if(mediaError){setError(mediaError);return;}
  if(!text.trim()&&!selectedAssets.length){setError("Add text or media before publishing.");return;}
  if(!window.confirm(`Publish this ${capability.label} to ${account.display_name} now?`))return;
  setPublishingQuickDraft(true);
   let saved:Draft|null=null;
  try{
    saved=await saveDraftApi(null,{
    account:Number(accountId),
    text,
    content_format:quickContentFormat,
    media:quickMediaIds,
   });
   const result=await publishDraftApi(saved.id,false);
   setNotice(result.detail);
   resetComposer();
   await load();
   }catch(err){
    if(saved){
     resetComposer();
     await load();
     setError(`Draft saved, but publication could not be queued: ${err instanceof Error?err.message:"Unknown error."}`);
    }else{
     setError(err instanceof Error?err.message:"Could not publish this post.");
    }
   }
  finally{setPublishingQuickDraft(false);}
 }
 async function scheduleDraft(draft:Draft){
  const value=window.prompt("Enter schedule date and time (local time, e.g. 2026-12-20T14:30):");
  if(!value)return;
  const date=new Date(value);
  if(Number.isNaN(date.getTime())){setError("Enter a valid local date and time.");return;}
  try{
   await scheduleDraftApi(draft.id,date.toISOString());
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
   const result=await publishDraftApi(draft.id,uncertain);
   setNotice(result.detail);await load();
  }catch(err){setError(err instanceof Error?err.message:"Publication request failed.");await load();}
 }
 function connectProvider(platform:string){
  window.location.assign(`/api/integrations/${platform}/connect/`);
 }
 async function disconnectAccount(account:Account){
  if(!window.confirm(`Remove local authorization for ${account.display_name}? You may also need to revoke the app in the platform's settings.`))return;
  try{
   await disconnectConnectedAccount(account.id);
   setNotice(`${account.display_name} authorization removed locally.`);
   await load();
  }catch(err){setError(err instanceof Error?err.message:"Could not disconnect the account.");}
 }
 async function subscribeWebhook(account:Account){
  try{
   await subscribeAccountWebhook(account.id);
   setNotice(`Real-time webhook enabled for ${account.display_name}.`);
   await load();
  }catch(err){setError(err instanceof Error?err.message:"Could not enable the webhook; polling remains available where supported.");}
 }
 async function loadComments(cursor?:string){
  const account=accounts.find(item=>item.id===Number(commentsAccountId));
  if(!account){setError("Select a connected account first.");return;}
  if(account.platform!=="x"&&!commentPostId.trim()){setError("Enter the platform post or video ID.");return;}
  setError("");
  try{
   const result=await getAccountComments(
    account.id,
    account.platform==="x"?"":commentPostId.trim(),
    cursor,
   );
   setComments(current=>cursor?[...current,...result.results]:result.results);
   setCommentsNextCursor(result.next_cursor);
  }catch(err){if(!cursor){setComments([]);setCommentsNextCursor(null);}setError(err instanceof Error?err.message:"Could not load comments.");}
 }
 async function submitReply(){
  const account=accounts.find(item=>item.id===Number(commentsAccountId));
  if(!account||!replyTarget||!replyText.trim()){setError("Select a comment and enter a reply.");return;}
  try{
   await sendAccountCommentReply(account.id,{
    post_id:commentPostId.trim(),
    comment_id:replyTarget,
    message:replyText.trim(),
   });
   setReplyText("");setReplyTarget("");setNotice("Reply sent through the platform API.");await loadComments();
  }catch(err){setError(err instanceof Error?err.message:"Could not send this reply.");}
 }
 async function requestInboxSync(){
  setError("");setNotice("");setSyncingInbox(true);
  try{
   await syncInbox();
   setNotice("Interaction sync queued. The inbox refreshes automatically.");
  }catch(err){setError(err instanceof Error?err.message:"Could not queue an inbox sync.");}
  finally{setSyncingInbox(false);}
 }
 async function requestCommentAnalysis(){
  try{
   await analyzePendingInteractions();
   setNotice("AI analysis queued. Results will appear in the inbox when ready.");
  }catch(err){setError(err instanceof Error?err.message:"Could not queue AI analysis.");}
 }
 async function retryCommentAnalysis(interaction:SocialInteraction){
  try{
   await analyzeInteraction(interaction.id);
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
   const saved=await saveReplyPreferencesApi(replyPreferences);
   setReplyPreferences(saved);
   setNotice("Reply preferences saved.");
  }catch(err){setError(err instanceof Error?err.message:"Could not save reply preferences.");}
  finally{setSavingReplyPreferences(false);}
 }
 async function generateInboxReply(interaction:SocialInteraction){
  if(interaction.reply_draft&&!window.confirm("Replace the current reply draft with a newly generated reply?"))return;
  setError("");setReplyBusyId(interaction.id);
  try{
   const generated=await generateInteractionReply(interaction.id,replyLanguage.trim()||"auto");
   updateInboxReply(interaction.id,generated);
   setConfirmSensitiveReplies(previous=>({...previous,[interaction.id]:false}));
   setNotice("AI reply generated as a draft. Review and approve it before publishing.");
  }catch(err){setError(err instanceof Error?err.message:"Could not generate an AI reply.");}
  finally{setReplyBusyId(null);}
 }
 async function saveInboxReply(interaction:SocialInteraction){
  setReplyBusyId(interaction.id);
  try{
   const saved=await updateInteractionReply(
    interaction.id,
    replyEdits[interaction.id]??interaction.reply_draft?.text??"",
   );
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
   const confirmReview=!!confirmSensitiveReplies[interaction.id];
   const approved=await approveInteractionReply(
    interaction.id,
    confirmReview,
    draft.safety_status==="sensitive"&&confirmReview,
   );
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
   const published=await publishInteractionReply(interaction.id,uncertain);
   updateInboxReply(interaction.id,published);
   setConfirmUnknownReplies(previous=>({...previous,[interaction.id]:false}));
   setNotice("Approved reply published.");
  }catch(err){setError(err instanceof Error?err.message:"Could not publish the approved reply.");await refreshInbox();}
  finally{setReplyBusyId(null);}
 }
 async function rejectInboxReply(interaction:SocialInteraction){
  setReplyBusyId(interaction.id);
  try{
   const rejected=await rejectInteractionReply(interaction.id);
   updateInboxReply(interaction.id,rejected);
   setNotice("Reply draft rejected.");
  }catch(err){setError(err instanceof Error?err.message:"Could not reject the reply.");}
  finally{setReplyBusyId(null);}
 }
 async function updateInteractionRead(interaction:SocialInteraction,is_read:boolean){
  try{
   await setInteractionRead(interaction.id,is_read);
   setInbox(previous=>inboxFilter==="unread"&&!is_read
    ?previous.filter(item=>item.id!==interaction.id)
    :previous.map(item=>item.id===interaction.id?{...item,is_read}:item));
   if(interaction.is_read!==is_read)setInboxUnread(previous=>Math.max(0,previous+(is_read?-1:1)));
  }catch(err){setError(err instanceof Error?err.message:"Could not update interaction status.");}
 }
 async function markAllInteractionsRead(){
  try{
   await markInteractionsRead();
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
 const connectedAccountCount=accounts.filter(account=>account.configured).length;
 const hasScheduledCampaignVersion=crossPostAccountIds.some(id=>Boolean(crossPostSchedules[id]));

 return {
  me,setMe,email,setEmail,password,setPassword,drafts,setDrafts,accounts,setAccounts,mediaAssets,setMediaAssets,
  crossPostSource,setCrossPostSource,crossPostAccountIds,setCrossPostAccountIds,crossPostCaptions,setCrossPostCaptions,
  crossPostCaptionTouched,setCrossPostCaptionTouched,crossPostMedia,setCrossPostMedia,crossPostSchedules,setCrossPostSchedules,
  crossPostFormats,setCrossPostFormats,publishingCapabilities,crossPostReviewed,setCrossPostReviewed,savingCrossPost,generatingGemini,uploadingMedia,adaptingAccountId,providers,
  analysisAvailability,replyAvailability,  replyPreferences,setReplyPreferences,replyLanguage,setReplyLanguage,replyEdits,setReplyEdits,
  replyBusyId,savingReplyPreferences,confirmSensitiveReplies,setConfirmSensitiveReplies,comments,setComments,commentsNextCursor,inbox,inboxUnread,
  inboxNextPage,inboxFilter,setInboxFilter,syncingInbox,error,setError,notice,setNotice,aiPrompt,setAiPrompt,aiText,
  analyticsReport,analyticsAdvice,analyticsBusy,agentConversations,agentConversationId,agentMessages,agentActions,agentPrompt,
  setAgentPrompt,agentBusy,agentPaused,confirmUnknownAgentPosts,setConfirmUnknownAgentPosts,confirmUnknownReplies,
  setConfirmUnknownReplies,accountId,setAccountId,quickAccount,quickPlatformCapability,quickFormats,quickCapability,
  quickContentFormat,quickMediaIds,publishingQuickDraft,commentsAccountId,setCommentsAccountId,commentPostId,setCommentPostId,
  replyTarget,setReplyTarget,replyText,setReplyText,text,setText,scheduleAt,setScheduleAt,editingId,view,setView,loading,
  loadInbox,refreshInbox,load,login,logout,changeCrossPostSource,toggleCrossPostAccount,updateCrossPostCaption,updateCrossPostFormat,
  adaptCrossPostCaption,uploadCampaignMedia,uploadMediaFile,createCrossPost,publishCrossPost,generate,runAgentMessage,setAgentEmergencyStop,
  generateAnalyticsRecommendations,loadAnalyticsReport,requestAnalyticsSync,startAgentConversation,selectAgentConversation,deleteAgentConversation,resolveAgentAction,
  resetComposer,editDraft,saveDraft,scheduleDraft,publishDraft,publishQuickDraftNow,changeQuickAccount,updateQuickFormat,
  toggleQuickMedia,connectProvider,disconnectAccount,subscribeWebhook,
  loadComments,submitReply,requestInboxSync,requestCommentAnalysis,retryCommentAnalysis,updateInboxReply,
  saveReplyPreferences,generateInboxReply,saveInboxReply,approveInboxReply,publishInboxReply,rejectInboxReply,
  updateInteractionRead,markAllInteractionsRead,loadMoreInbox,calendar,audienceChart,connectedAccountCount,
  hasScheduledCampaignVersion,
 };
}

