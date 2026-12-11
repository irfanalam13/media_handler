import {redirect} from "next/navigation";

export default function Home({searchParams}:{searchParams:Record<string,string|string[]|undefined>}){
 const query=new URLSearchParams();
 for(const [key,value] of Object.entries(searchParams)){
  if(typeof value==="string")query.set(key,value);
  else if(Array.isArray(value))value.forEach(item=>query.append(key,item));
 }
 const search=query.toString();
 redirect(search?`/dashboard?${search}`:"/dashboard");
}
