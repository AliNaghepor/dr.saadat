import type { ReactNode } from 'react';
import { Printer } from 'lucide-react';
import { printElement } from '../utils/printing';
export const workspaceCard = 'workspace-card rounded-2xl border border-[var(--border)] bg-[var(--surface-1)] p-4';
export const workspaceButton = 'inline-flex min-h-9 items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2 text-sm font-medium disabled:opacity-40';
export const workspacePrimary = 'inline-flex min-h-9 items-center gap-2 rounded-xl bg-[#6E45C5] px-4 py-2 text-sm font-bold text-white disabled:opacity-40';

export function WorkspaceHeader({title, subtitle, children}:{title:string;subtitle:string;children?:ReactNode}){
  return <header className={workspaceCard+' workspace-header flex flex-wrap items-center justify-between gap-4'}>
    <div><h2 className="text-base font-bold">{title}</h2><p className="mt-1 text-xs text-[var(--text-muted)]">{subtitle}</p></div>
    {children}
  </header>;
}

export function WorkspaceTabs<Key extends string>({label,tabs,active,onChange}:{label:string;tabs:readonly {id:Key;label:string}[];active:Key;onChange:(id:Key)=>void}){
  return <nav aria-label={label} className="workspace-tabs flex flex-wrap gap-2 border-b border-[var(--border)] pb-2">
    {tabs.map(({id,label:title})=><button type="button" key={id} aria-current={active===id?'page':undefined}
      className={active===id?workspacePrimary:workspaceButton} onClick={()=>onChange(id)}>{title}</button>)}
  </nav>;
}

export function PrintWorkspace({label, selector, disabled=false}:{label:string;selector:string;disabled?:boolean}){
  return <button type="button" disabled={disabled} onClick={()=>printElement(selector)} className={workspacePrimary}><Printer size={15} aria-hidden="true"/>{label}</button>;
}
