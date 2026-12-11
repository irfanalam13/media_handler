"use client";

import {useState} from "react";
import {useWorkspace} from "@/features/workspace/WorkspaceProvider";
import PageHeader from "@/features/workspace/PageHeader";
import {inputClass} from "@/shared/styles/form";
import type {MediaAsset,PublishingFormat} from "@/shared/types/workspace";

function MediaPreview({assets,format}:{assets:MediaAsset[];format:PublishingFormat}){
 if(!assets.length)return null;
 const frameClass=format==="story"?"aspect-[9/16] max-h-80":"aspect-video";
 return <div className="mt-3 grid gap-2 sm:grid-cols-2">
  {assets.map(asset=>{
   const name=asset.filename||asset.file?.split("/").pop()||"Uploaded media";
   const mediaType=asset.content_type.toLowerCase();
   return <div key={asset.id} className="overflow-hidden rounded-lg border bg-white">
    {asset.file&&mediaType.startsWith("image/")
     ?<img className={`${frameClass} w-full bg-slate-100 object-contain`} src={asset.file} alt={name}/>
     :asset.file&&mediaType.startsWith("video/")
      ?<video className={`${frameClass} w-full bg-slate-100 object-contain`} src={asset.file} controls playsInline aria-label={name}/>
      :<div className={`${frameClass} flex items-center justify-center bg-slate-100 p-4 text-center text-xs text-slate-600`}>
       {mediaType.startsWith("video/")?"Video preview unavailable":"Image preview unavailable"} · {name}
      </div>}
    <p className="truncate px-2 py-1 text-xs text-slate-600">{name}</p>
   </div>;
  })}
 </div>;
}

export default function CreatePage(){
 const {
  accounts,crossPostSource,crossPostAccountIds,crossPostCaptions,crossPostReviewed,crossPostMedia,crossPostFormats,
  publishingCapabilities,
  crossPostSchedules,mediaAssets,aiPrompt,aiText,generatingGemini,uploadingMedia,adaptingAccountId,
  savingCrossPost,hasScheduledCampaignVersion,accountId,text,scheduleAt,editingId,
  quickAccount,quickPlatformCapability,quickFormats,quickCapability,quickContentFormat,quickMediaIds,publishingQuickDraft,
  setAiPrompt,setCrossPostSource,setCrossPostMedia,setCrossPostSchedules,setCrossPostReviewed,
  setText,setScheduleAt,changeQuickAccount,updateQuickFormat,toggleQuickMedia,publishQuickDraftNow,
  changeCrossPostSource,toggleCrossPostAccount,updateCrossPostCaption,updateCrossPostFormat,
  adaptCrossPostCaption,uploadCampaignMedia,uploadMediaFile,createCrossPost,generate,saveDraft,resetComposer,
 }=useWorkspace();

 const authorizedAccounts=accounts.filter(account=>account.configured);
 const quickSelectedMedia=mediaAssets.filter(asset=>quickMediaIds.includes(asset.id));
 const [campaignFile,setCampaignFile]=useState<File|null>(null);

 async function uploadSelectedCampaignFile(){
  if(!campaignFile)return;
  if(await uploadMediaFile(campaignFile))setCampaignFile(null);
 }

 return <div className="page-stack create-page">
  <PageHeader eyebrow="PUBLISHING STUDIO" title="Create content" description="Start with a campaign idea, then review each platform version before saving or publishing."/>
  <section className="page-panel composer-panel">
   <div className="flex flex-wrap items-start justify-between gap-3">
    <div><h2 className="font-semibold">Cross-platform composer</h2><p className="mt-1 text-xs text-slate-500">Each account gets an independent caption, media selection, and schedule.</p></div>
    <span className="rounded-full bg-slate-100 px-3 py-1 text-xs text-slate-600">Platform versions stay separate</span>
   </div>
   <p className="mt-3 rounded-lg border border-indigo-100 bg-indigo-50 px-3 py-2 text-xs leading-5 text-indigo-950">
    Schedule each selected platform version independently. After saving, Celery Beat checks due posts every minute and the worker publishes them through that account&apos;s platform API. Keep the <code>beat</code>, <code>worker</code>, and Redis services running; schedule times use your local timezone.
   </p>
   <form onSubmit={event=>{event.preventDefault();void createCrossPost(false);}} className="mt-4 space-y-4">
    <div className="gemini-studio">
     <div className="gemini-heading">
      <span className="gemini-mark" aria-hidden="true">G</span>
      <div><p className="gemini-title">Gemini writing studio</p><p className="gemini-subtitle">Turn a brief into a first draft, then tailor it for each account.</p></div>
     </div>
     <label className="gemini-label">Your brief
      <textarea className={`${inputClass} h-24 bg-white`} maxLength={10000} value={aiPrompt} onChange={event=>setAiPrompt(event.target.value)} placeholder="Describe the idea, audience, tone, and any details Gemini should include…"/>
     </label>
     <div className="gemini-actions">
      <button type="button" disabled={generatingGemini||!aiPrompt.trim()} onClick={()=>void generate()} className="gemini-generate">
       {generatingGemini?<><span className="button-spinner" aria-hidden="true"/>Writing with Gemini…</>:"Generate campaign copy"}
      </button>
      <p>Uses <code>GEMINI_API_KEY</code> from the backend environment. The key stays server-side.</p>
     </div>
     {aiText&&<details className="gemini-last-result"><summary>Preview the latest Gemini draft</summary><p>{aiText}</p></details>}
    </div>
    <label className="block text-sm">Campaign source and starting copy
     <textarea className={`${inputClass} h-28`} maxLength={10000} value={crossPostSource} onChange={event=>changeCrossPostSource(event.target.value)} placeholder="Generate with Gemini above or write your original idea here…"/>
    </label>
    <div>
     <h3 className="text-sm font-medium">Choose authorized accounts</h3>
     {authorizedAccounts.length===0
      ?<p className="mt-2 text-xs text-slate-500">Connect an account before creating platform versions.</p>
      :<div className="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">{authorizedAccounts.map(account=><label key={account.id} className="flex items-center gap-2 rounded-lg border p-3 text-sm">
       <input type="checkbox" checked={crossPostAccountIds.includes(account.id)} onChange={event=>toggleCrossPostAccount(account.id,event.target.checked)}/>
       <span>{account.display_name} <span className="text-xs text-slate-500">({account.platform})</span></span>
      </label>)}</div>}
    </div>
    <section aria-labelledby="campaign-media-title" className="campaign-media-panel">
     <div className="flex flex-wrap items-start justify-between gap-4">
      <div>
       <h3 id="campaign-media-title" className="text-sm font-semibold">Upload media to your library</h3>
       <p className="mt-1 max-w-xl text-xs leading-5 text-slate-600">Choose an image or video, review its filename, then upload it. Uploaded files stay in your library until you assign them to a platform version.</p>
      </div>
      <label htmlFor="campaign-media-file" className={`inline-flex cursor-pointer items-center justify-center rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 shadow-sm transition hover:border-slate-400 hover:bg-slate-100 ${uploadingMedia?"pointer-events-none opacity-50":""}`}>
       {campaignFile?"Choose a different file":"Choose file"}
      </label>
      <input
       id="campaign-media-file"
       className="sr-only"
       type="file"
       accept="image/*,video/*"
       aria-label="Choose an image or video for the campaign"
       disabled={uploadingMedia}
       onChange={event=>{
        setCampaignFile(event.currentTarget.files?.[0]||null);
        event.currentTarget.value="";
       }}
      />
     </div>
     {campaignFile
      ?<div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-indigo-200 bg-white p-3">
       <div className="flex min-w-0 items-center gap-3">
        <span aria-hidden="true" className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-indigo-50 text-indigo-700">
         {campaignFile.type.startsWith("video/")?"▶":"▧"}
        </span>
        <div className="min-w-0">
         <p className="truncate text-sm font-medium text-slate-900">{campaignFile.name}</p>
         <p className="text-xs text-slate-500">{campaignFile.type||"Media file"} · {campaignFile.size<1024*1024?`${Math.max(1,Math.round(campaignFile.size/1024))} KB`:`${(campaignFile.size/(1024*1024)).toFixed(1)} MB`}</p>
        </div>
       </div>
       <div className="flex items-center gap-2">
        <button type="button" onClick={()=>setCampaignFile(null)} disabled={uploadingMedia} className="rounded-lg px-3 py-2 text-xs text-slate-600 hover:bg-slate-100 disabled:opacity-50">Remove</button>
        <button type="button" onClick={()=>void uploadSelectedCampaignFile()} disabled={uploadingMedia} className="rounded-lg bg-indigo-700 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-800 disabled:opacity-50">
         {uploadingMedia?"Uploading…":"Upload to library"}
        </button>
       </div>
      </div>
      :<p className="mt-4 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-500">
       No file selected. {mediaAssets.length?`${mediaAssets.length} asset${mediaAssets.length===1?" is":"s are"} already in your library.`:"Choose a file to see its name here before uploading."}
      </p>}
     <p className="mt-3 text-xs text-slate-500">After upload, assign assets separately under each platform version. Choose a different file at any time.</p>
    </section>
    {crossPostAccountIds.length>0&&<div className="grid gap-4 xl:grid-cols-2">{crossPostAccountIds.map(id=>{
     const account=accounts.find(item=>item.id===id);
     if(!account)return null;
     const caption=crossPostCaptions[id]||"";
     const selectedMedia=crossPostMedia[id]||[];
     const platformCapability=publishingCapabilities.find(item=>item.platform===account.platform);
     const formats=platformCapability?.formats||[];
     const selectedFormat=crossPostFormats[id]||"feed";
     const capability=formats.find(item=>item.format===selectedFormat)||formats[0];
     return <article key={id} className="platform-version-card rounded-xl border border-slate-200 p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
       <div><h3 className="font-medium">{account.display_name} · {account.platform}</h3><p className="mt-1 text-xs text-slate-500">{capability?.detail||"Loading this platform's publishing requirements…"}</p></div>
       <button type="button" disabled={adaptingAccountId===id||!crossPostSource.trim()} onClick={()=>void adaptCrossPostCaption(account)} className="rounded-lg border px-3 py-2 text-xs disabled:opacity-50">{adaptingAccountId===id?"Adapting…":"Adapt with Gemini"}</button>
      </div>
      <label className="mt-3 block text-sm">Publishing format
       <select className={inputClass} value={capability?.format||"feed"} disabled={!formats.length} onChange={event=>updateCrossPostFormat(id,event.target.value as PublishingFormat)}>
        {formats.map(format=><option key={format.format} value={format.format}>{format.label}</option>)}
       </select>
       {!formats.length&&<span className="mt-1 block text-xs text-slate-500">Publishing options are unavailable.</span>}
      </label>
      {!!platformCapability?.unavailable_formats.length&&<details className="text-xs text-slate-500">
       <summary className="cursor-pointer">Other formats unavailable for {account.platform}</summary>
       <ul className="mt-1 list-disc space-y-1 pl-5">{platformCapability.unavailable_formats.map(format=><li key={format.format}><strong>{format.label}:</strong> {format.detail}</li>)}</ul>
      </details>}
      <label className="mt-3 block text-sm">{selectedFormat==="story"?"Internal note (not sent to Instagram)":"Platform-specific caption"}
       <textarea className={`${inputClass} h-28`} maxLength={10000} value={caption} onChange={event=>updateCrossPostCaption(id,event.target.value)} placeholder={`Write a ${account.platform} version`}/>
      </label>
      {account.platform==="x"&&<p className={`mt-1 text-xs ${caption.length>280?"text-red-700":"text-slate-500"}`}>{caption.length}/280 characters recommended</p>}
      <div className="mt-3 rounded-lg bg-slate-50 p-3">
       <p className="text-xs font-medium text-slate-600">{account.platform} · {capability?.label||"Preview"}</p>
       <p className="mt-2 whitespace-pre-wrap text-sm">{selectedFormat==="story"?"Stories are published with the selected media; text overlays are not sent by this integration.":caption||"Your platform caption preview appears here."}</p>
       <MediaPreview assets={mediaAssets.filter(asset=>selectedMedia.includes(asset.id))} format={selectedFormat}/>
      </div>
      <fieldset className="mt-3">
       <legend className="text-sm font-medium">Media for this version</legend>
       {mediaAssets.length===0?<p className="mt-1 text-xs text-slate-500">Upload an image or video to select it here.</p>
        :<div className="mt-2 grid gap-2 sm:grid-cols-2">{mediaAssets.map(asset=>{
         const mime=asset.content_type.toLowerCase();
         const assetType=mime.startsWith("image/")?"image":mime.startsWith("video/")?"video":null;
         const isSelected=selectedMedia.includes(asset.id);
         return <label key={asset.id} className="flex items-center gap-2 rounded border bg-white p-2 text-xs">
          <input type="checkbox" checked={isSelected} disabled={(!capability&&!isSelected)||(!isSelected&&(!assetType||!capability?.media_types.includes(assetType)||selectedMedia.length>=(capability?.max_media??0)))} onChange={event=>{
           setCrossPostMedia(previous=>({...previous,[id]:event.target.checked?[...selectedMedia,asset.id]:selectedMedia.filter(mediaId=>mediaId!==asset.id)}));
           setCrossPostReviewed(previous=>({...previous,[id]:false}));
          }}/>
          <span className="min-w-0 truncate">{asset.filename||asset.file?.split("/").pop()||"Uploaded media"} <span className="text-slate-500">· {asset.content_type||"unknown type"}</span></span>
         </label>;
        })}</div>}
      </fieldset>
      <label className="mt-3 block text-sm">Schedule this version (optional)
       <input className={inputClass} type="datetime-local" value={crossPostSchedules[id]||""} onChange={event=>setCrossPostSchedules(previous=>({...previous,[id]:event.target.value}))}/>
       <span className="mt-1 block text-xs text-slate-500">This time applies only to {account.display_name}.</span>
      </label>
      <label className="mt-3 flex items-start gap-2 text-xs text-slate-700">
       <input type="checkbox" className="mt-0.5" checked={!!crossPostReviewed[id]} onChange={event=>setCrossPostReviewed(previous=>({...previous,[id]:event.target.checked}))}/>
       <span>{account.platform==="facebook"&&selectedFormat==="reel"
        ?"I understand this Reel is published publicly to my Page, and I reviewed Meta's Reel disclosure and API requirements."
        :`I reviewed this ${capability?.label||"post"} and its media for ${account.platform} and its current API requirements.`}</span>
      </label>
     </article>;
    })}</div>}
    <div className="campaign-actions">
     <button type="submit" disabled={savingCrossPost||crossPostAccountIds.length===0} className="campaign-save">{savingCrossPost?"Working…":"Save platform versions"}</button>
     <button type="button" disabled={savingCrossPost||crossPostAccountIds.length===0||hasScheduledCampaignVersion} onClick={()=>void createCrossPost(true)} className="campaign-publish">{savingCrossPost?"Working…":"Create & publish now"}</button>
     <p>{hasScheduledCampaignVersion?"Clear scheduled times to publish immediately; saved versions will keep their schedules.":"Publishing queues each reviewed version through its connected platform API."}</p>
    </div>
   </form>
  </section>
  <section id="quick-compose" className="page-panel quick-composer-panel">
   <div className="flex items-center justify-between">
    <h2 className="font-semibold">{editingId?"Edit post":"Quick single-account draft"}</h2>
    {editingId&&<button type="button" onClick={resetComposer} className="text-xs underline">Cancel</button>}
   </div>
   {!editingId&&<p className="mt-2 text-xs text-slate-500">For one account. Use the campaign composer above to prepare and publish reviewed versions across accounts.</p>}
   <form onSubmit={saveDraft} className="mt-4">
    <label className="block text-sm">Account
     <select className={inputClass} value={accountId} onChange={event=>changeQuickAccount(event.target.value)} required>
      <option value="">Select account</option>
      {quickAccount&&!quickAccount.configured&&<option value={quickAccount.id}>{quickAccount.display_name} ({quickAccount.platform}, reconnect to publish)</option>}
      {authorizedAccounts.map(account=><option key={account.id} value={account.id}>{account.display_name} ({account.platform})</option>)}
     </select>
    </label>
    {quickAccount&&<div className="mt-4 space-y-4">
     {quickFormats.length>0
      ?<>
       <label className="block text-sm">Publishing format
        <select className={inputClass} value={quickContentFormat} onChange={event=>updateQuickFormat(event.target.value as PublishingFormat)}>
         {quickFormats.map(format=><option key={format.format} value={format.format}>{format.label}</option>)}
        </select>
       </label>
       {quickCapability&&<p className="text-xs text-slate-600">{quickCapability.detail}</p>}
       {!!quickPlatformCapability?.unavailable_formats.length&&<details className="text-xs text-slate-500">
        <summary className="cursor-pointer">Formats unavailable for {quickAccount.platform}</summary>
        <ul className="mt-1 list-disc space-y-1 pl-5">{quickPlatformCapability.unavailable_formats.map(format=><li key={format.format}><strong>{format.label}:</strong> {format.detail}</li>)}</ul>
       </details>}
      </>
      :<p className="text-xs text-amber-700">Publishing capabilities are unavailable for this account. Refresh the page or try again later.</p>}
     <label className="block text-sm">{quickContentFormat==="story"?"Internal note (not sent to Instagram)":"Post text"}
      <textarea className={`${inputClass} h-32`} maxLength={10000} value={text} onChange={event=>setText(event.target.value)} required={quickContentFormat!=="story"}/>
     </label>
     <div>
      <label className="block text-sm">Upload media
       <input className={`${inputClass} bg-white`} type="file" accept="image/*,video/*" disabled={uploadingMedia} onChange={event=>void uploadCampaignMedia(event,asset=>{
        const type=asset.content_type.toLowerCase().startsWith("image/")
         ?"image":asset.content_type.toLowerCase().startsWith("video/")?"video":null;
        if(!type||!quickCapability?.media_types.includes(type)){
         return;
        }
        toggleQuickMedia(asset.id,true);
       })}/>
      </label>
      <p className="mt-1 text-xs text-slate-500">{quickCapability?.media_required?"This format requires media. ":""}{quickCapability?.media_types.length?`Select up to ${quickCapability.max_media} compatible item(s) from your library.`:"This format does not accept media."}</p>
      {mediaAssets.length===0
       ?<p className="mt-2 text-xs text-slate-500">No media uploaded yet.</p>
       :<fieldset className="mt-3">
        <legend className="text-sm font-medium">Media for this post</legend>
        <div className="mt-2 grid gap-2 sm:grid-cols-2">{mediaAssets.map(asset=>{
         const contentType=asset.content_type.toLowerCase();
         const type=contentType.startsWith("image/")?"image":contentType.startsWith("video/")?"video":null;
         const selected=quickMediaIds.includes(asset.id);
         const compatible=!!quickCapability&&!!type&&quickCapability.media_types.includes(type);
         const name=asset.filename||asset.file?.split("/").pop()||"Uploaded media";
         return <label key={asset.id} className="flex items-center gap-2 rounded border bg-white p-2 text-xs">
          <input type="checkbox" checked={selected} disabled={(!compatible&&!selected)||(!selected&&quickMediaIds.length>=(quickCapability?.max_media??0))} onChange={event=>toggleQuickMedia(asset.id,event.target.checked)}/>
          <span className="min-w-0 truncate">{name} <span className="text-slate-500">· {asset.content_type||"unknown type"}</span></span>
         </label>;
        })}</div>
       </fieldset>}
     </div>
     <div className="rounded-lg bg-slate-50 p-4" aria-live="polite">
      <p className="text-xs font-medium text-slate-600">{quickAccount.platform} · {quickCapability?.label||"Preview"}</p>
      <p className="mt-2 whitespace-pre-wrap text-sm">{quickContentFormat==="story"?"Stories publish with media; this note is not sent to Instagram.":text||"Your post text preview appears here."}</p>
      <MediaPreview assets={quickSelectedMedia} format={quickContentFormat}/>
     </div>
    </div>}
    <label className="mt-4 block text-sm">Schedule time (optional)
     <input className={inputClass} type="datetime-local" value={scheduleAt} onChange={event=>setScheduleAt(event.target.value)}/>
     <span className="mt-1 block text-xs text-slate-500">Saved drafts publish automatically at this time while Celery Beat and the worker are running.</span>
    </label>
    <div className="mt-4 flex flex-wrap gap-2">
     <button type="submit" disabled={publishingQuickDraft} className="rounded-lg bg-slate-900 px-4 py-2 text-sm text-white disabled:opacity-50">{scheduleAt?"Save and schedule":"Save draft"}</button>
     <button type="button" disabled={publishingQuickDraft||editingId!==null||!quickAccount?.configured||!quickCapability||!!scheduleAt||(!text.trim()&&!quickSelectedMedia.length)||(!!quickCapability.media_required&&!quickSelectedMedia.length)} onClick={()=>void publishQuickDraftNow()} className="rounded-lg border border-slate-300 px-4 py-2 text-sm disabled:opacity-50">{publishingQuickDraft?"Publishing…":"Publish now"}</button>
    </div>
    {editingId&&<p className="mt-2 text-xs text-slate-500">Use the Posts page to publish an existing draft after reviewing its current status.</p>}
   </form>
  </section>
 </div>;
}
