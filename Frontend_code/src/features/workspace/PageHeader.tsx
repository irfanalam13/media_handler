import type {ReactNode} from "react";

type PageHeaderProps={
 eyebrow:string;
 title:string;
 description:string;
 actions?:ReactNode;
};

export default function PageHeader({eyebrow,title,description,actions}:PageHeaderProps){
 return <header className="page-header">
  <div className="page-heading-copy">
   <p className="eyebrow">{eyebrow}</p>
   <h1>{title}</h1>
   <p>{description}</p>
  </div>
  {actions&&<div className="page-header-actions">{actions}</div>}
 </header>;
}
