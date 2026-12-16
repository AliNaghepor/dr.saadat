import type { LucideIcon } from 'lucide-react';

export function ReviewWorkspaceHeader({breadcrumb,title,description,icon:Icon}:{breadcrumb:string;title:string;description:string;icon:LucideIcon}) {
  return <header className="space-y-2 px-1 py-1">
    <p className="text-xs text-[var(--text-muted)]">مطب <span aria-hidden="true"> / </span> {breadcrumb}</p>
    <div className="flex items-center gap-3">
      <span className="grid size-10 shrink-0 place-items-center rounded-lg border border-[var(--border)] bg-[var(--surface-1)] text-[var(--primary-text)]"><Icon size={20} aria-hidden="true"/></span>
      <div className="min-w-0"><h2 className="text-lg font-bold text-[var(--text-primary)]">{title}</h2><p className="text-xs text-[var(--text-muted)]">{description}</p></div>
    </div>
  </header>;
}

export function ReviewWorkspaceNav<K extends string>({label,tabs,active,onChange}:{label:string;tabs:readonly {id:K;label:string}[];active:K;onChange:(id:K)=>void}) {
  return <nav aria-label={label} className="flex max-w-full items-stretch gap-1 overflow-x-auto rounded-xl border border-[var(--border)] bg-[var(--surface-1)] px-2">
    {tabs.map(({id,label:title})=><button type="button" key={id} onClick={()=>onChange(id)} aria-current={active===id?'page':undefined}
      className={'min-h-11 shrink-0 whitespace-nowrap border-b-2 px-3 text-xs focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] '+(active===id?'border-[var(--primary)] font-extrabold text-[var(--primary-text)]':'border-transparent font-medium text-[var(--text-muted)] hover:text-[var(--text-primary)]')}>{title}</button>)}
  </nav>;
}
