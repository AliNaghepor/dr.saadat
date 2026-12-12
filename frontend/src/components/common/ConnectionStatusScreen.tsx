import { CircleCheck, Database, RefreshCw, ShieldCheck, WifiOff } from 'lucide-react';
import { WindowFrame } from '../layout/WindowFrame';

type Props = {
  kind: 'checking' | 'unavailable' | 'recovered';
  title: string;
  detail: string;
  note: string;
  warning?: string;
  actionLabel: string;
  busy: boolean;
  onAction: () => void;
};

export function ConnectionStatusScreen({ kind, title, detail, note, warning, actionLabel, busy, onAction }: Props) {
  const StateIcon = kind === 'recovered' ? CircleCheck : kind === 'unavailable' ? WifiOff : Database;
  return (
    <div dir="rtl" className="flex h-screen w-full flex-col overflow-hidden bg-[#101329] text-[#F4F2FF]">
      <WindowFrame/>
      <main className="flex min-h-0 flex-1 items-start justify-center overflow-y-auto bg-[radial-gradient(ellipse_at_top,#272550_0%,#101329_70%)] px-4 py-6 sm:px-8 sm:py-10">
        <section aria-labelledby="host-connection-title" className="my-auto w-full max-w-xl rounded-3xl border border-[#404168] bg-[#1C2039] p-5 shadow-2xl shadow-black/30 sm:p-8">
          <div className="space-y-4">
            <div className="flex items-center gap-3">
              <span className="grid size-12 shrink-0 place-items-center rounded-2xl bg-[#302A57] text-[#D5C9FF]">
                <StateIcon aria-hidden="true" size={23} />
              </span>
              <p className="text-sm font-medium text-[#CDC3F2]">وضعیت ارتباط با میزبان مطب</p>
            </div>
            <div className="space-y-2">
              <h1 id="host-connection-title" className="text-xl leading-relaxed font-bold sm:text-2xl">{title}</h1>
              <p role="status" className="text-sm leading-7 text-[#DADAF0]">{detail}</p>
            </div>
            {warning && (
              <p className="rounded-2xl border border-[#6553A7] bg-[#2D254C] p-4 text-sm leading-7 text-[#E9E0FF]">{warning}</p>
            )}
            <button type="button" disabled={busy}
              onClick={onAction}
              className="inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-xl bg-[#6741C7] px-4 py-3 text-sm font-bold text-white transition-colors hover:bg-[#5832B7] focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#DDD0FF] disabled:cursor-wait disabled:bg-[#3A3458] disabled:text-[#E2D9FF] sm:w-auto">
              <RefreshCw aria-hidden="true" size={16} className={busy ? 'motion-safe:animate-spin' : undefined} />
              {actionLabel}
            </button>
          </div>
          <div className="mt-6 flex items-start gap-2 border-t border-[#404168] pt-4 text-xs leading-6 text-[#C6C9E2]">
            <ShieldCheck aria-hidden="true" size={17} className="mt-1 shrink-0 text-[#BDB1F8]" />
            <p>{note}</p>
          </div>
        </section>
      </main>
    </div>
  );
}
