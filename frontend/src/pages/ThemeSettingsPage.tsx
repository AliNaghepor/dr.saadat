import { useState } from "react";
import { Check, Palette, ShieldCheck } from "lucide-react";

type ThemeId="royal-navy"|"arctic-silver"|"dark";
const themes:{id:ThemeId;name:string;subtitle:string;description:string;colors:[string,string,string,string];sidebar:string;topbar:string}[]=[
 {id:"royal-navy",name:"سرمه‌ای سلطنتی",subtitle:"Royal Navy",description:"سرمه‌ای عمیق با جزئیات طلایی و کنتراست مناسب کار طولانی",colors:["#0B1424","#142239","#D1B06A","#3A506D"],sidebar:"#08101E",topbar:"#14233B"},
 {id:"arctic-silver",name:"سفید یخی و آبی",subtitle:"Arctic Silver",description:"تمیز، روشن و پزشکی با سطوح سفید و آبی یخی",colors:["#EEF3F7","#FFFFFF","#2F6894","#C9D5DF"],sidebar:"#E2EAF0",topbar:"#FFFFFF"},
 {id:"dark",name:"ذغالی و بنفش",subtitle:"Charcoal",description:"رسمی، مدرن و کم‌نور با سطوح ذغالی و تأکید بنفش",colors:["#171821","#242631","#7449C8","#A5A7B9"],sidebar:"#20212B",topbar:"#242631"}
];
function readTheme():ThemeId{const value=window.localStorage.getItem("saadat_ui_theme");return value==="arctic-silver"||value==="dark"||value==="royal-navy"?value:"royal-navy";}
export function ThemeSettingsPage(){
 const [selected,setSelected]=useState<ThemeId>(readTheme);
 const apply=(theme:ThemeId)=>{setSelected(theme);window.localStorage.setItem("saadat_ui_theme",theme);document.documentElement.dataset.theme=theme;window.dispatchEvent(new Event("saadat-theme-change"));};
 return <div className="page-stack theme-settings-page">
  <section className="page-heading-row"><div><p className="eyebrow">تنظیمات ظاهری</p><h1>پوسته برنامه</h1><p className="page-subtitle">یکی از سه پوسته اصلی نرم‌افزار مرجع را انتخاب کنید. تغییر ظاهر بلافاصله اعمال و برای دفعات بعد ذخیره می‌شود.</p></div><div className="theme-heading-icon"><Palette size={23}/></div></section>
  <section className="panel theme-settings-panel">
   <div className="panel-heading"><div><h2>انتخاب تم</h2><p>تم انتخاب‌شده روی تمام بخش‌های سامانه اعمال می‌شود.</p></div><span className="theme-count">۳ پوسته</span></div>
   <div className="theme-options">
    {themes.map(theme=><button type="button" key={theme.id} className={`theme-option ${selected===theme.id?"theme-option-selected":""}`} onClick={()=>apply(theme.id)} aria-pressed={selected===theme.id}>
     <div className="theme-preview" style={{backgroundColor:theme.colors[0],borderColor:theme.colors[3]}}>
      <div className="theme-preview-sidebar" style={{backgroundColor:theme.sidebar}}>
       <i style={{backgroundColor:theme.colors[2]}}/><i/><i/><i/>
      </div>
      <div className="theme-preview-workspace">
       <div className="theme-preview-topbar" style={{backgroundColor:theme.topbar}}/>
       <div className="theme-preview-cards">
        {[0,1,2].map(n=><div key={n} style={{backgroundColor:theme.colors[1],borderColor:theme.colors[3]}}><i style={{backgroundColor:theme.colors[2]}}/><i style={{backgroundColor:theme.colors[3]}}/></div>)}
       </div>
      </div>
     </div>
     <div className="theme-option-heading"><span><b>{theme.name}</b><small>{theme.subtitle}</small></span>{selected===theme.id&&<span className="theme-selected-mark"><Check size={16}/></span>}</div>
     <p>{theme.description}</p>
    </button>)}
   </div>
   <div className="theme-note"><ShieldCheck size={17}/><span>انتخاب پوسته فقط ظاهر سامانه را تغییر می‌دهد و روی اطلاعات بیماران، نوبت‌ها و داده‌های ذخیره‌شده اثری ندارد.</span></div>
  </section>
 </div>;
}
