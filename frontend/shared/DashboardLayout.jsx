import { useState } from "react";
import {
  Activity, ArrowDownLeft, ArrowLeft, ArrowUpLeft, CalendarDays, CircleDollarSign,
  Archive, ClipboardList, FileText, FlaskConical, Layers3, ShieldCheck, Stethoscope, UsersRound, Wallet,
} from "lucide-react";
const fa = (value) => String(value).replace(/\d/g, digit => "۰۱۲۳۴۵۶۷۸۹"[Number(digit)]);
const money = (value) => value == null ? "—" : value.toLocaleString("fa-IR");
const reportGroups = {
  all: "همه",
  clinical: "بیماران و درمان",
  finance: "مالی و بیمه",
  operations: "عملیات مطب",
};

import "../studio/management-dashboard.css";
const segments = (values, max) => values.map((value, i) => [
  585 - i * 550 / Math.max(1, values.length - 1), 143 - value / max * 122,
]);
const path = (points) => points.map(([x, y], i) => `${i ? "L" : "M"}${x},${y}`).join(" ");

function RevenueChart({ period, active, onActive, scale }) {
  const max = Math.max(3, Math.ceil(Math.max(...period.patient, ...period.insurance) / scale / 3) * 3);
  const primary = segments(period.patient.map(n => n / scale), max);
  const secondary = segments(period.insurance.map(n => n / scale), max);
  return (
    <div className="md-chart">
      <div className="md-axis" aria-hidden="true">
        {[1, 2 / 3, 1 / 3, 0].map((n) => <span key={n}>{fa(Math.round(n * max))}</span>)}
      </div>
      <svg viewBox="0 0 620 160" preserveAspectRatio="none" aria-hidden="true">
        <defs><linearGradient id="md-fill" x2="0" y2="1">
          <stop stopColor="var(--md-accent)" stopOpacity=".35" />
          <stop offset="1" stopColor="var(--md-accent)" stopOpacity=".025" />
        </linearGradient></defs>
        {[21, 62, 102, 143].map((y) => <path key={y} d={`M18 ${y}H602`} className="md-gridline" />)}
        <path d={`${path(primary)} L35,143 H585 Z`} fill="url(#md-fill)" />
        <path d={path(primary)} className="md-series" />
        {period.hasInsurance && <path d={path(secondary)} className="md-series md-series-alt" />}
        <path d={`M${primary[active][0]} 18V143`} className="md-crosshair" />
        {(period.hasInsurance ? [primary, secondary] : [primary]).map((pts, i) => <circle key={i} cx={pts[active][0]} cy={pts[active][1]} r="5" className={i ? "md-point md-point-alt" : "md-point"} />)}
      </svg>
      <div className="md-chart-periods" style={{ "--md-periods": period.labels.length }} aria-label="جزئیات بازهٔ نمودار">
        {period.labels.map((label, index) => (
          <button key={label} aria-pressed={active === index} onClick={() => onActive(index)}>{label}</button>
        ))}
      </div>
    </div>
  );
}

const reportIcons = [UsersRound, CalendarDays, Wallet, ShieldCheck, CircleDollarSign,
  Wallet, Layers3, UsersRound, Layers3, FlaskConical, FileText, Archive];

function ReportOverview({ report, caption, go, demo }) {
  const [group, setGroup] = useState("all");
  const maxDoctor = Math.max(1,...(report.doctors ?? []).map((row) => row.count));
  const maxService = Math.max(1,...(report.treatments ?? []).filter((row) => !row.other).map((row) => row.count));
  return (
    <section className="md-report-overview" aria-labelledby="md-reports-title">
      <header className="md-reports-head">
        <div>
          <span className="md-section-kicker"><ClipboardList size={15} /> گزارش‌های مطب</span>
          <h2 id="md-reports-title">عملکرد بالینی مطب</h2>
          <small>نمای کلی در بازهٔ انتخابی · {caption}</small>
        </div>
        <span className="md-report-badge">{demo ? "دادهٔ آزمایشی" : "آمار ثبت‌شدهٔ مطب"}</span>
      </header>
      <div className="md-clinical-grid">
        {report.doctors !== null && <section className="md-card md-ranking" aria-labelledby="md-doctors-title">
          <header><span className="md-tile"><Stethoscope /></span><div>
            <h2 id="md-doctors-title">عملکرد پزشکان</h2>
            <small>تعداد خدمات انجام‌شده و بیماران یکتای هر پزشک</small>
          </div></header>
          <ol className="md-ranking-list">
            {!report.doctors.length && <li>در این بازه درمانی ثبت نشده.</li>}
            {report.doctors.map((row, i) => (
              <li key={row.name + i}>
                <span className="md-rank-name">{row.name}<small>{fa(row.patients)} بیمار</small></span>
                <span className="md-bar-track" aria-hidden="true"><i style={{width: row.count / maxDoctor * 100 + "%"}} /></span>
                <strong>{fa(row.count)} <small>خدمت</small></strong>
              </li>
            ))}
          </ol>
          <p className="md-rank-note">اگر یک بیمار نزد دو پزشک درمان شده باشد، برای هر پزشک جداگانه شمرده می‌شود.</p>
          <button className="md-report-link" onClick={() => go(10, 1)}>جزئیات عملکرد پزشک <ArrowLeft size={14} /></button>
        </section>}
        {report.treatments !== null && <section className="md-card md-ranking md-services" aria-labelledby="md-services-title">
          <header><span className="md-tile tone-1"><Activity /></span><div>
            <h2 id="md-services-title">درمان‌های پرتکرار</h2>
            <small>{fa(report.count)} خدمت انجام‌شده · به تفکیک خدمت واقعی</small>
          </div></header>
          <ol className="md-ranking-list">
            {!report.treatments.length && <li>در این بازه درمانی ثبت نشده.</li>}
            {report.treatments.map((row, i) => (
              <li key={row.name + i} className={row.other ? "md-other-services" : undefined}>
                <span className="md-rank-name">{row.name}</span>
                <span className="md-bar-track" aria-hidden="true"><i style={{width: Math.min(1, row.count / maxService) * 100 + "%"}} /></span>
                <strong>{fa(row.count)} <small>خدمت</small></strong>
              </li>
            ))}
          </ol>
          <button className="md-report-link" onClick={() => go(3, 4)}>سوابق درمان <ArrowLeft size={14} /></button>
        </section>}
      </div>
      <details className="md-module-details" open={demo || undefined}>
      <summary>جزئیات شاخص‌های ماژول‌ها</summary>
      <div className="md-report-toolbar">
        <h3>شاخص‌های هر ماژول</h3>
        <div className="md-report-filter" aria-label="دستهٔ گزارش">
          {Object.entries(reportGroups).map(([id, label]) => (
            <button key={id} aria-pressed={id === group} onClick={() => setGroup(id)}>{label}</button>
          ))}
        </div>
      </div>
      <div className="md-module-grid">
        {!report.cards.some(card => group === "all" || group === card.group) && <p>گزارشی در این دسته در دسترس نیست.</p>}
        {report.cards.map((card, i) => {
          if (group !== "all" && group !== card.group) return null;
          const Icon = reportIcons[card.icon ?? i] ?? ClipboardList;
          return (
            <section key={card.name} className="md-card md-module">
              <header><span className={`md-tile tone-${i % 4}`}><Icon /></span><h3>{card.name}</h3>
                <button className="md-module-link" aria-label={`مشاهدهٔ ${card.name}`} onClick={() => go(...card.route)}><ArrowUpLeft size={17} /></button>
              </header>
              <dl>{card.metrics.map(({label, value}) => <div key={label}><dt>{label}</dt><dd>{money(value)}</dd></div>)}</dl>
              {card.snapshot && <div className="md-snapshot"><span>وضعیت فعلی · {card.snapshot[0]}</span><strong>{money(card.snapshot[1])}</strong></div>}
            </section>
          );
        })}
      </div>
      </details>
    </section>
  );
}

export default function DashboardLayout({ go, period, patient, insurance, report, snapshots, controls, status, error, demo = false }) {
  const [picked, setActive] = useState(null);
  const active = picked?.id === period.id ? Math.min(picked.index, period.labels.length - 1) : period.labels.length - 1;
  const total = patient == null ? null : patient + (insurance ?? 0);
  const patientPercent = total ? Math.round(patient / total * 100) : 0;
  const scale = Math.max(...period.patient, ...period.insurance) >= 1_000_000 ? 1_000_000 : 1;
  const quick = [
    { label: "نوبت‌های باقی‌مانده", key: "appointments_left", icon: CalendarDays, note: "رزرو یا تأییدشدهٔ امروز", route: [2, 0] },
    { label: "کار لابراتوار دیرکرده", key: "lab_overdue", icon: FlaskConical, note: "نیازمند پیگیری", route: [4, 1] },
    { label: "اقساط سررسید امروز", key: "installments_today", icon: Wallet, note: "در انتظار دریافت", route: [5, 4] },
    { label: "اقلام زیر حداقل موجودی", key: "low_stock", icon: Layers3, note: "نیازمند تأمین", route: [9, 0] },
  ].filter(row => snapshots[row.key] != null).map(row => ({ ...row, value: fa(snapshots[row.key]) }));
  return (
    <div className={demo ? "md-dashboard" : "md-dashboard md-dashboard-compact"}>
      <section className="md-summary" aria-label="خلاصه عملکرد مالی">
        <div className="md-summary-copy">
          <span className="md-eyebrow"><Activity size={16}/> عملکرد مالی مطب</span>
          <div className="md-total"><strong>{money(total)}</strong><span>ریال</span></div>
          <p>{period.hasInsurance ? "مجموع دریافتی بیمار و وصول بیمه" : "دریافتی بیماران"} <span>·</span> {period.caption}</p>
        </div>
        <div className="md-range" aria-label="بازه گزارش">
          {controls}
        </div>
      </section>
      {status && <p className="md-card" role={error ? "alert" : "status"}>{status}</p>}
      {report && <>
      {!demo && <ReportOverview report={report} caption={period.caption} go={go} demo={demo} />}
      {demo && <div className="md-kpis" aria-label="شاخص‌ها">
        {[
          [Wallet, "دریافت از بیماران", money(patient), "ریال در بازهٔ انتخابی", 5],
          [ShieldCheck, "وصول از بیمه", insurance == null ? null : money(insurance), "ریال در بازهٔ انتخابی", 6],
          [CircleDollarSign, "مطالبات باز", snapshots.receivables == null ? null : money(snapshots.receivables), "ریال · ماندهٔ فعلی", 7],
          [Activity, "درمان‌های ثبت‌شده", snapshots.treatments_today == null ? null : fa(snapshots.treatments_today), "خدمت انجام‌شده امروز", 3],
        ].map(([Icon, title, value, note, route], i) => value == null ? null : (
          <button className="md-kpi" key={title} onClick={() => go(route)}>
            <span className={`md-tile tone-${i}`}><Icon /></span>
            <span className="md-kpi-copy"><small>{title}</small><strong>{value}</strong><small>{note}</small></span>
            <ArrowUpLeft className="md-jump" />
          </button>
        ))}
      </div>}
      <div className="md-main-grid">
        <section className="md-card md-revenue">
          <header><div><h2>روند دریافتی‌ها</h2><small>{period.hasInsurance ? "تفکیک دریافتی بیمار و وصول بیمه" : "دریافتی بیمار"} · {scale === 1 ? "ریال" : "میلیون ریال"}</small></div></header>
          <RevenueChart period={period} active={active} onActive={index => setActive({id: period.id, index})} scale={scale} />
          <div className="md-legend" aria-live="polite">
            <span><i /> بیمار: <strong>{money(period.patient[active])}</strong></span>
            {period.hasInsurance && <span><i /> بیمه: <strong>{money(period.insurance[active])}</strong></span>}
            <small>{period.labels[active]} · ریال</small>
          </div>
        </section>
        {period.hasInsurance && <section className="md-card md-channel">
          <header><div><h2>ترکیب دریافتی‌ها</h2><small>سهم هر منبع از کل دریافتی</small></div><ArrowDownLeft /></header>
          <div className="md-donut" style={{ "--md-patient-pct": patientPercent + "%" }} aria-label="سهم دریافتی بیماران">
            <div><strong>{total ? fa(patientPercent) + "٪" : "—"}</strong><small>از بیماران</small></div>
          </div>
          <div className="md-channel-row"><span><i /> بیمار</span><strong>{total ? fa(patientPercent) + "٪" : "—"}</strong></div>
          <div className="md-channel-row"><span><i /> بیمه</span><strong>{total ? fa(100 - patientPercent) + "٪" : "—"}</strong></div>
        </section>}
      </div>
      {quick.length > 0 && <section className="md-card md-ops">
        <header><div><h2>پیگیری‌های امروز</h2><small>مواردی که امروز نیاز به اقدام دارند</small></div></header>
        <div className="md-ops-grid">
          {quick.map(({ label, value, icon: Icon, note, route }, i) => (
            <button key={label} onClick={() => go(...route)}>
              <span className={`md-tile tone-${i}`}><Icon /></span>
              <span><strong>{value} · {label}</strong><small>{note}</small></span><ArrowLeft />
            </button>
          ))}
        </div>
      </section>}
      {demo && <ReportOverview report={report} caption={period.caption} go={go} demo={demo} />}
      </>}
    </div>
  );
}
