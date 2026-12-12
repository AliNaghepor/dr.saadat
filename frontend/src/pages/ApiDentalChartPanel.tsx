import React, { useCallback, useEffect, useState } from 'react';
import { Loader2, X } from 'lucide-react';
import { treatmentsApi, type ApiToothChartItem, type ApiToothStatusHistory } from '../api/treatments';
import { toPersianDigits } from '../utils/jalali';
import { useClinicOptional } from '../context/ClinicContext';
import { ToothNumberDisplay } from '../components/dental/ToothNumberDisplay';

const statuses = [
  ['unrecorded', 'ثبت‌نشده'], ['healthy', 'سالم'], ['caries', 'پوسیدگی'],
  ['restored', 'ترمیم‌شده'], ['crowned', 'روکش‌شده'], ['root_canal_treated', 'عصب‌کشی‌شده'],
  ['missing', 'غایب'], ['extracted', 'کشیده‌شده'], ['implant', 'ایمپلنت'],
  ['fractured', 'شکسته'], ['under_observation', 'تحت‌نظر'], ['untreated', 'درمان‌نشده'],
  ['needs_evaluation', 'نیازمند بررسی'],
] as const;

type Props = { patientId: string; patientName: string; canManage: boolean; canReadHistory: boolean; onClose: () => void; embedded?: boolean };

export const ApiDentalChartPanel: React.FC<Props> = ({ patientId, patientName, canManage, canReadHistory, onClose, embedded = false }) => {
  const notation=useClinicOptional()?.currentUser?.toothNumberDisplay;
  const [teeth, setTeeth] = useState<ApiToothChartItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState('');
  const [selected, setSelected] = useState<ApiToothChartItem | null>(null);
  const [status, setStatus] = useState('healthy');
  const [note, setNote] = useState('');
  const [history, setHistory] = useState<ApiToothStatusHistory[]>([]);
  const [historyError, setHistoryError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try { setTeeth(await treatmentsApi.getToothChart(patientId)); }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'دریافت چارت دندان ناموفق بود.'); }
    finally { setLoading(false); }
  }, [patientId]);

  useEffect(() => { void load(); }, [load]);

  const openTooth = async (tooth: ApiToothChartItem) => {
    setSelected(tooth);
    setStatus(tooth.status === 'unrecorded' ? 'healthy' : tooth.status);
    setNote(tooth.note || '');
    setHistory([]);
    setHistoryError('');
    if (canReadHistory) {
      try { setHistory(await treatmentsApi.getToothStatusHistory(patientId, tooth.fdi_code)); }
      catch (reason) { setHistoryError(reason instanceof Error ? reason.message : 'دریافت تاریخچه دندان ناموفق بود.'); }
    }
  };

  const save = async () => {
    if (!selected || !canManage) return;
    setSaving(selected.fdi_code);
    setError('');
    try {
      await treatmentsApi.updateToothStatus(patientId, selected.fdi_code, { status, note });
      setSelected(null);
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'ثبت وضعیت دندان ناموفق بود.');
    } finally { setSaving(''); }
  };

  const statusLabel = (value: string) => statuses.find(([key]) => key === value)?.[1] || value;

  return <div className={embedded ? "w-full" : "fixed inset-0 z-[60] flex items-center justify-center bg-black/70 p-3"}><section dir="rtl" className={embedded ? "w-full rounded-2xl border border-[#3D4050] bg-[#242631] p-5" : "max-h-[94vh] w-full max-w-5xl overflow-y-auto rounded-2xl border border-[#3D4050] bg-[#242631] p-5 shadow-2xl"}><header className="mb-4 flex items-center justify-between"><div><h3 className="font-bold text-[#F4F3F8]">چارت دندان بیمار</h3><p className="mt-1 text-xs text-[#A6A7B8]">{patientName}</p></div><button onClick={onClose} className="rounded-lg p-2 text-[#A6A7B8]"><X size={18}/></button></header>
    {loading ? <div className="p-10 text-center text-[#A6A7B8]"><Loader2 className="mx-auto animate-spin"/>در حال دریافت چارت...</div> : error ? <p role="alert" className="rounded-lg border border-rose-400/30 bg-rose-400/10 p-3 text-xs text-rose-200">{error}<button onClick={() => void load()} className="mr-3 underline">تلاش مجدد</button></p> : <><div className="mb-4 flex flex-wrap gap-2 text-[10px]">{statuses.filter(([key]) => key !== 'unrecorded').map(([key,label]) => <span key={key} className="rounded-full border border-[#3D4050] px-2 py-1 text-[#B9B8C8]">{label}</span>)}</div><div className="grid grid-cols-4 gap-2 sm:grid-cols-8">{teeth.map(tooth => <button key={tooth.fdi_code} onClick={() => void openTooth(tooth)} className={`rounded-lg border p-2 text-center transition hover:border-[#59A7F5] ${tooth.status === 'healthy' ? 'border-emerald-500/40 bg-emerald-500/10' : tooth.status === 'unrecorded' ? 'border-[#3D4050] bg-[#171821]' : 'border-amber-500/40 bg-amber-500/10'}`}><strong className="block text-sm text-[#F4F3F8]">{<ToothNumberDisplay toothNumber={tooth.fdi_code} notation={notation ?? tooth.display_notation} compact/>}</strong><span className="mt-1 block text-[10px] text-[#A6A7B8]">{statusLabel(tooth.status)}</span></button>)}</div><p className="mt-3 text-[11px] text-[#85869A]">شناسه مرجع دندان در API همواره FDI است؛ کد نمایشی مطابق ترجیح ثبت‌شده کاربر نمایش داده می‌شود.</p></>}
    {selected && <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/70 p-4"><section className="w-full max-w-lg rounded-2xl border border-[#3D4050] bg-[#242631] p-5"><div className="flex items-center justify-between"><h4 className="font-bold text-[#F4F3F8]">دندان {<ToothNumberDisplay toothNumber={selected.fdi_code} notation={notation ?? selected.display_notation} compact/>} — {selected.tooth_name}</h4><button onClick={() => setSelected(null)} className="p-2 text-[#A6A7B8]"><X size={16}/></button></div><p className="mt-1 text-xs text-[#A6A7B8]">وضعیت فعلی: {statusLabel(selected.status)}{selected.recorded_on ? ' · ' + selected.recorded_on : ''}</p>{canManage ? <div className="mt-4 space-y-3"><label className="block text-xs text-[#B9B8C8]">وضعیت جدید<select value={status} onChange={event => setStatus(event.target.value)} className="mt-1 h-10 w-full rounded-lg border border-[#3D4050] bg-[#171821] px-3 text-sm text-white">{statuses.filter(([key]) => key !== 'unrecorded').map(([key,label]) => <option key={key} value={key}>{label}</option>)}</select></label><label className="block text-xs text-[#B9B8C8]">یادداشت<textarea value={note} onChange={event => setNote(event.target.value)} rows={3} maxLength={4000} className="mt-1 w-full rounded-lg border border-[#3D4050] bg-[#171821] p-3 text-sm text-white"/></label><button disabled={Boolean(saving)} onClick={() => void save()} className="w-full rounded-lg bg-[#59A7F5] py-2 text-sm font-bold text-white disabled:opacity-50">{saving ? 'در حال ثبت...' : 'ثبت وضعیت در سرور'}</button></div> : <p className="mt-4 rounded-lg bg-[#171821] p-3 text-xs text-[#B9B8C8]">دسترسی ویرایش چارت دندان فعال نیست؛ این اطلاعات فقط‌خواندنی هستند.</p>}{canReadHistory && <div className="mt-4 border-t border-[#3D4050] pt-3"><h5 className="text-xs font-bold text-[#F4F3F8]">تاریخچه تغییرات</h5>{historyError && <p role="alert" className="mt-2 text-xs text-rose-300">{historyError}</p>}{history.length ? history.map(item => <div key={item.id} className="mt-2 text-xs text-[#B9B8C8]">{item.changed_at} · {statusLabel(item.old_status || 'unrecorded')} ← {statusLabel(item.new_status)}{item.note ? ' · ' + item.note : ''}</div>) : !historyError && <p className="mt-2 text-xs text-[#85869A]">تاریخچه‌ای برای این دندان ثبت نشده است.</p>}</div>}<p className="mt-3 text-[10px] text-[#85869A]">تاریخ آخرین ثبت: {selected.recorded_on ? toPersianDigits(selected.recorded_on) : '—'}</p></section></div>}
  </section></div>;
};
