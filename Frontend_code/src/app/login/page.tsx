"use client";

import {FormEvent,useEffect,useState} from "react";
import {useRouter} from "next/navigation";
import {api,ApiError} from "@/lib/api";

export default function LoginPage(){
 const router=useRouter();
 const [email,setEmail]=useState("");
 const [password,setPassword]=useState("");
 const [error,setError]=useState("");
 const [loading,setLoading]=useState(false);

 useEffect(()=>{
  let active=true;
  api("/auth/me/").then(()=>{
   if(active)router.replace("/dashboard");
  }).catch((err)=>{
   if(active&&!(err instanceof ApiError&&(err.status===401||err.status===403))){
    setError(err instanceof Error?err.message:"Could not check your session.");
   }
  });
  return ()=>{active=false;};
 },[router]);

 async function login(event:FormEvent){
  event.preventDefault();
  setLoading(true);
  setError("");
  try{
   await api("/auth/login/",{method:"POST",body:JSON.stringify({email,password})});
   router.replace("/dashboard");
  }catch(err){
   setError(err instanceof Error?err.message:"Sign-in failed.");
  }finally{
   setLoading(false);
  }
 }

 return <main className="signin-shell">
  <div className="signin-layout">
   <section className="signin-promo" aria-label="Social Media Handler">
    <div>
     <p className="signin-promo-eyebrow">YOUR SOCIAL WORKSPACE</p>
     <h2>Every channel.<br/>One clear view.</h2>
     <p>Plan content, publish with confidence, and keep conversations moving from one focused workspace.</p>
    </div>
    <div className="signin-promo-foot"><span className="promo-orbit" aria-hidden="true"/><span>Built for thoughtful publishing across platforms.</span></div>
   </section>
   <form onSubmit={login} className="signin-card">
   <div className="brand-mark" aria-hidden="true">S</div>
   <p className="eyebrow">SOCIAL MEDIA HANDLER</p>
   <h1>Welcome back</h1>
   <p className="signin-description">Sign in to plan, publish, and follow conversations across your social channels.</p>
   <label className="signin-label">Email
    <input className="mt-1 w-full rounded-lg border border-slate-300 p-2.5 text-sm" type="email" autoComplete="username" value={email} onChange={event=>setEmail(event.target.value)} required/>
   </label>
   <label className="signin-label">Password
    <input className="mt-1 w-full rounded-lg border border-slate-300 p-2.5 text-sm" type="password" autoComplete="current-password" value={password} onChange={event=>setPassword(event.target.value)} required/>
   </label>
   {error&&<p role="alert" className="signin-error">{error}</p>}
   <button disabled={loading} className="signin-submit">{loading?"Signing in…":"Sign in to workspace"}</button>
   <p className="signin-footnote">Your social workspace, brought together.</p>
   </form>
  </div>
 </main>;
}
