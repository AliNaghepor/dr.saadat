import { formatPalmerCode } from "../src/utils/toothNotation";
import React, { useState, useRef, useEffect } from "react";
import { createRoot } from "react-dom/client";
import {
  LayoutDashboard,
  Users,
  CalendarDays,
  Stethoscope,
  FlaskConical,
  Wallet,
  ShieldCheck,
  ChartPie,
  Contact,
  Boxes,
  ChartNoAxesCombined,
  Printer,
  Settings,
  KeyRound,
  Search,
  Bell,
  ChevronLeft,
  ChevronRight,
  Plus,
  ArrowUpLeft,
  X,
  Check,
  SlidersHorizontal,
  Activity,
  ArrowDownLeft,
  Menu,
  UserRound,
  Ellipsis,
} from "lucide-react";
import {
  sections,
  names,
  docs,
  fa,
  money,
  spec,
  forms,
  cell,
  patientFields,
} from "./catalog";
import "./theme.css";
const icons = [
  LayoutDashboard,
  Users,
  CalendarDays,
  Stethoscope,
  FlaskConical,
  Wallet,
  ShieldCheck,
  ChartPie,
  Contact,
  Boxes,
  ChartNoAxesCombined,
  Printer,
  Settings,
  KeyRound,
];
const range = (n) => Array.from({ length: n }, (_, i) => i);
const today = "شنبه، ۲۱ آذر ۱۴۰۵";
function Tooth() {
  return (
    <svg
      viewBox="0 0 42 46"
      width="36"
      height="40"
      fill="none"
      stroke="currentColor"
      strokeWidth="3"
      strokeLinecap="round"
    >
      <path d="M22 6C-1 -5 1 17 7 28Q14 53 18 32Q21 20 24 32Q29 53 35 27Q44 1 29 5L18 10" />
      <path d="M11 16q0-3 3-4" />
    </svg>
  );
}
function Avatar({ i = 0 }) {
  return (
    <span className={"avatar a" + (i % 4)}>
      {names[i]
        .split(" ")
        .map((x) => x[0])
        .join("‌")}
    </span>
  );
}
function Tag({ children }) {
  return (
    <span
      className={
        "tag " +
        (/دیرکرد|کمبود|لغو|فوری/.test(children)
          ? "red"
          : /انتظار|پیگیری|ارسال|سررسید|پرداخت نشده/.test(children)
            ? "amber"
            : /درمان|بررسی|رزرو/.test(children)
              ? "blue"
              : "green")
      }
    >
      {children}
    </span>
  );
}
function Panel({ title, action, children, cls = "" }) {
  return (
    <section className={"panel " + cls}>
      {title && (
        <header>
          <h3>{title}</h3>
          {action}
        </header>
      )}
      {children}
    </section>
  );
}
function Dialog({ close, title, children }) {
  let ref = useRef();
  useEffect(() => {
    const el = ref.current;
    el.showModal();
    return () => el.close();
  }, []);
  return (
    <dialog ref={ref} onCancel={close}>
      <header>
        <h3>{title}</h3>
        <button aria-label="بستن" onClick={close}>
          <X />
        </button>
      </header>
      {children}
    </dialog>
  );
}
function Fields({ list, index, edit = false }) {
  return (
    <div className="fields">
      {list.split("|").map((k) => {
        const choices = {
          پزشک: docs,
          "پزشک معالج": docs,
          بیمار: names,
          جنسیت: ["زن", "مرد"],
          روش: ["کارت‌خوان", "نقدی", "واریز بانکی"],
          بیمه: ["ایران", "آسیا", "آزاد", "دانا"],
          شیفت: ["صبح", "عصر"],
          انبار: ["اصلی", "اتاق درمان", "استریل"],
          نقش: ["منشی", "مدیر", "دستیار", "پزشک"],
        }[k];
        return (
          <label key={k}>
            {k}
            {/مبلغ|قیمت|حقوق|سقف|تعرفه/.test(k) && " (ریال)"}
            {choices ? (
              <select defaultValue={choices[index % choices.length]}>
                {choices.map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            ) : (
              <input
                type={k.includes("رمز") ? "password" : "text"}
                dir={/تلفن|تاریخ|ساعت|کد ملی/.test(k) ? "ltr" : "rtl"}
                defaultValue={
                  edit
                    ? {
                        نام: names[index].split(" ")[0],
                        "نام خانوادگی": names[index].split(" ")[1],
                      }[k] || cell(k, index)
                    : k === "مدت (دقیقه)"
                      ? "۱"
                      : ""
                }
                placeholder={/تاریخ|سررسید|تحویل/.test(k) ? "۱۴۰۵/۰۹/۲۱" : k}
              />
            )}
          </label>
        );
      })}
    </div>
  );
}
function Trend({ period }) {
  let data = period
    ? [18, 30, 22, 44, 37, 56, 52, 59, 48, 66, 61, 79]
    : [20, 34, 27, 51, 43, 59, 76];
  let points = data.map((n, i) => [
    550 - (i * 540) / (data.length - 1),
    113 - n * 1.25,
  ]);
  let path = "M" + points.map((p) => p.join(",")).join(" L");
  return (
    <div className="trend">
      <svg
        viewBox="0 0 560 125"
        preserveAspectRatio="none"
        aria-label="روند نمونه دریافتی‌ها"
      >
        <defs>
          <linearGradient id="wash" x1="0" y1="0" x2="0" y2="1">
            <stop stopColor="#7054ec" stopOpacity=".24" />
            <stop offset="1" stopColor="#7054ec" stopOpacity=".01" />
          </linearGradient>
        </defs>
        {[15, 46, 77, 108].map((y) => (
          <path
            key={y}
            d={"M0 " + y + "h560"}
            stroke="#e5e9f4"
            strokeDasharray="4 5"
          />
        ))}
        <path d={path + "L10 120H550Z"} fill="url(#wash)" />
        <path
          d={path}
          fill="none"
          stroke="#6747dc"
          strokeWidth="3.1"
          strokeLinejoin="round"
        />
        {points.map(([x, y], i) => (
          <circle
            key={i}
            cx={x}
            cy={y}
            r={i === points.length - 1 ? 5 : 3.3}
            stroke="#6747dc"
            strokeWidth="2"
            fill="white"
          >
            <title>{money(data[i] * 1000000)} ریال</title>
          </circle>
        ))}
      </svg>
      <footer>
        {(period
          ? ["فروردین", "خرداد", "مرداد", "مهر", "آذر", "بهمن"]
          : [
              "یکشنبه",
              "دوشنبه",
              "سه‌شنبه",
              "چهارشنبه",
              "پنجشنبه",
              "جمعه",
              "امروز",
            ]
        ).map((x) => (
          <small key={x}>{x}</small>
        ))}
      </footer>
    </div>
  );
}
function Stats({ items }) {
  return (
    <div className="stats">
      {items.map(([label, value, Icon, detail], i) => (
        <Panel key={label}>
          <div className={"tile a" + i}>
            <Icon />
          </div>
          <div>
            <small>{label}</small>
            <strong>{value}</strong>
            <small>{detail}</small>
          </div>
        </Panel>
      ))}
    </div>
  );
}
function Home({ go, pick }) {
  let [period, setPeriod] = useState(0);
  return (
    <>
      <Stats
        items={[
          ["نوبت‌های امروز", "۱۲", CalendarDays, "۵ نوبت باقی‌مانده"],
          ["درمان تکمیل‌شده", "۸", Activity, "از ۱۱ خدمت امروز"],
          ["دریافتی امروز", "۷۶٬۰۰۰٬۰۰۰", Wallet, "ریال"],
          ["پیگیری لابراتوار", "۲", FlaskConical, "گذشته از موعد تحویل"],
        ]}
      />
      <div className="home">
        <div className="stack">
          <Panel
            title="برنامه امروز"
            action={
              <button className="link" onClick={() => go(2)}>
                همه نوبت‌ها <ChevronLeft />
              </button>
            }
          >
            {range(5).map((i) => (
              <button key={i} className="visit" onClick={() => pick(i)}>
                <bdi>{cell("ساعت", i + 7)}</bdi>
                <Avatar i={i} />
                <b>
                  {names[i]}
                  <small>{cell("خدمت", i)}</small>
                </b>
                <small>{docs[i % 3]}</small>
                <Tag>
                  {
                    [
                      "در حال درمان",
                      "در انتظار",
                      "تأیید شده",
                      "رزرو شده",
                      "تأیید شده",
                    ][i]
                  }
                </Tag>
                <ChevronLeft />
              </button>
            ))}
          </Panel>
          <Panel
            title="روند دریافتی‌ها"
            action={
              <select
                aria-label="بازه نمودار"
                value={period}
                onChange={(e) => setPeriod(+e.target.value)}
              >
                <option value="0">هفت روز اخیر</option>
                <option value="1">سال جاری</option>
              </select>
            }
          >
            <small>مبالغ به ریال</small>
            <Trend period={period} />
          </Panel>
        </div>
        <div className="stack">
          <section className="summary">
            <small>پذیرش بعدی • ساعت ۱۵:۰۰</small>
            <h2>آرمان نوری</h2>
            <p>درمان ریشه ‌ · ‌ دکتر نیک‌فر</p>
            <button onClick={() => pick(1)}>
              مشاهده پرونده <ArrowUpLeft />
            </button>
            <Tooth />
          </section>
          <Panel title="دسترسی سریع">
            <div className="quick">
              {[
                [1, "پرونده جدید", UserRound],
                [3, "ثبت درمان", Stethoscope],
                [5, "دریافت وجه", Wallet],
                [4, "ارسال به لابراتوار", FlaskConical],
              ].map(([m, t, I], i) => (
                <button key={m} onClick={() => go(m, 0, i === 0)}>
                  <I />
                  {t}
                </button>
              ))}
            </div>
          </Panel>
          <Panel title="نیاز به پیگیری">
            {[
              [4, 1, "۲ سفارش با تأخیر", "red"],
              [5, 4, "۳ قسط سررسید امروز", "amber"],
              [9, 0, "۴ کالا زیر حداقل موجودی", "blue"],
            ].map(([m, t, l, c]) => (
              <button
                key={m}
                className={"notice " + c}
                onClick={() => go(m, t)}
              >
                <i />
                {l}
                <ChevronLeft />
              </button>
            ))}
          </Panel>
        </div>
      </div>
    </>
  );
}
function Calendar({ day, setDay, week }) {
  let days = week ? range(7).map((i) => 21 + i) : range(35).map((i) => i);
  return (
    <Panel title="آذر ۱۴۰۵" action={<small>تقویم شمسی</small>}>
      <div className="calendar">
        {"ش ی د س چ پ ج".split(" ").map((x) => (
          <b key={x}>{x}</b>
        ))}
        {days.map((n) =>
          n < 1 || n > 30 ? (
            <span key={n} />
          ) : (
            <button key={n} aria-pressed={day === n} onClick={() => setDay(n)}>
              {fa(n)}
            </button>
          ),
        )}
      </div>
    </Panel>
  );
}
function Patient({ index, pick, go }) {
  return (
    <div className="patient">
      <Avatar i={index} />
      <select
        aria-label="انتخاب بیمار"
        value={index}
        onChange={(e) => pick(+e.target.value, false)}
      >
        {names.map((n, i) => (
          <option value={i} key={n}>
            {n}
          </option>
        ))}
      </select>
      <small>پرونده {fa(1842 - index)}</small>
      <span>{docs[index % 3]}</span>
      <span>بیمه {cell("بیمه", index)}</span>
      <button className="link" onClick={() => go(1, 1)}>
        مشاهده پرونده <ChevronLeft />
      </button>
    </div>
  );
}
function Dental({ chart, open }) {
  let [kids, K] = useState(false),
    [palmer, P] = useState(false),
    [selected, S] = useState([16]),
    [surface, F] = useState("O");
  let count = kids ? 5 : 8;
  return (
    <div className="split">
      <div className="stack">
        <Panel
          title="انتخاب دندان"
          action={
            <div className="row">
              <button
                onClick={() => {
                  K(!kids);
                  S([]);
                }}
              >
                {kids ? "شیری" : "دائمی"}
              </button>
              <button onClick={() => P(!palmer)}>
                {palmer ? "Palmer" : "FDI"}
              </button>
            </div>
          }
        >
          <div className="teeth" dir="ltr">
            {[0, 1].map((r) => (
              <div key={r}>
                {range(count * 2).map((i) => {
                  let num =
                    (kids ? 40 : 0) +
                    (r ? (i < count ? 40 : 30) : i < count ? 10 : 20) +
                    (i < count ? count - i : i - count + 1);
                  return (
                    <button
                      key={num}
                      aria-pressed={selected.includes(num)}
                      onClick={() =>
                        S(
                          selected.includes(num)
                            ? selected.filter((v) => v !== num)
                            : [...selected, num],
                        )
                      }
                    >
                      <Tooth />
                      {palmer ? formatPalmerCode(num) : num}
                    </button>
                  );
                })}
              </div>
            ))}
          </div>
          <div className="row">
            سطح دندان{" "}
            {["O", "M", "D", "B", "L"].map((x) => (
              <button key={x} aria-pressed={x === surface} onClick={() => F(x)}>
                {x}
              </button>
            ))}
          </div>
        </Panel>
        <Panel title={chart ? "وضعیت بالینی" : "مشخصات خدمت"}>
          <Fields
            list={
              chart
                ? "وضعیت|تاریخ|پزشک|یادداشت"
                : "خدمت واقعی|تعرفه مرجع|پزشک|دستیار|معرفی‌نامه|معادل بیمه"
            }
          />
        </Panel>
      </div>
      <Panel title={chart ? "تاریخچه دندان" : "خلاصه درمان"}>
        <p>
          دندان‌های انتخابی ‌{" "}
          <bdi>
            {selected
              .map((n) => (palmer ? formatPalmerCode(n) : n))
              .join(" · ") || "—"}
          </bdi>
        </p>
        <p>سطح ‌ {surface}</p>
        {chart ? (
          <p>نمونه سوابق • ترمیم کامپوزیت</p>
        ) : (
          <>
            <label>
              <input type="checkbox" /> فقط بیمه
            </label>
            <label>
              <input type="checkbox" /> مخفی از پذیرش
            </label>
            <Bill
              lines={[
                "تعرفه واقعی",
                "مبنای بیمه",
                "فرانشیز",
                "سهم بیمه",
                "سهم بیمار",
              ]}
              amounts={[10000000, 8000000, 800000, 7200000, 2800000]}
            />
          </>
        )}
        <button
          disabled={!selected.length}
          className="primary full"
          onClick={() => open("مرور درمان", "شرح|یادداشت")}
        >
          مرور و تأیید
        </button>
      </Panel>
    </div>
  );
}
function Bill({ lines, amounts }) {
  return (
    <dl>
      {lines.map((l, i) => (
        <div key={l}>
          <dt>{l}</dt>
          <dd>{money(amounts[i])} ریال</dd>
        </div>
      ))}
    </dl>
  );
}
function Pay({ tab, open }) {
  let [num, N] = useState(4);
  return (
    <div className="split">
      <Panel title={sections[5].tabs[tab]}>
        {tab === 3 ? (
          <>
            <Fields list="تعهد پرونده|تاریخ اولین قسط" />
            <label>
              تعداد اقساط
              <select value={num} onChange={(e) => N(+e.target.value)}>
                {[2, 3, 4, 6].map((x) => (
                  <option value={x} key={x}>
                    {fa(x)}
                  </option>
                ))}
              </select>
            </label>
            <Bill
              lines={range(num).map(
                (i) =>
                  "قسط " +
                  fa(i + 1) +
                  " • " +
                  ["دی", "بهمن", "اسفند", "فروردین", "اردیبهشت", "خرداد"][i],
              )}
              amounts={range(num).map(() => 12000000 / num)}
            />
          </>
        ) : (
          <Fields
            list={
              tab === 2
                ? "دلیل صدور رسید صفر|توضیحات"
                : "نقدی (ریال)|کارت‌خوان (ریال)|پایانه|پیگیری کارت|انتقال بانکی (ریال)|پیگیری انتقال|تخفیف (ریال)|علت تخفیف"
            }
          />
        )}
        <button
          className="primary"
          onClick={() => open("مرور " + sections[5].tabs[tab], "یادداشت")}
        >
          بررسی نهایی <ArrowDownLeft />
        </button>
      </Panel>
      <Panel title="وضعیت حساب">
        <Bill
          lines={["مانده اقساط", "بدهی عادی", "مانده کل"]}
          amounts={[3000000, 12000000, 15000000]}
        />
        <small>مقادیر نمونه برای بررسی چیدمان</small>
      </Panel>
    </div>
  );
}
function List({ m, t, index, pick, open, day }) {
  const [q, Q] = useState(""),
    [page, R] = useState(0),
    [filter, H] = useState(""),
    [sort, B] = useState(false);
  const key = m + "." + t,
    cols = (spec[key] || spec[m] || spec["2.0"]).split("|");
  const order = m === 4,
    appt = m === 2 && t < 3;
  function value(k, i) {
    if (appt && k === "بیمار") return names[(day - 21 + i + 24) % 12];
    if (k === "وضعیت") {
      if (order)
        return t === 2
          ? "دریافت شده"
          : [0, 3].includes(i)
            ? "دیرکرد"
            : t === 3
              ? "دریافت شده"
              : "ارسال شده";
      if (appt) return ["در انتظار", "تأیید شده", "رزرو شده"][i % 3];
      if (m === 9) return i % 3 === 0 ? "کمبود" : "موجود";
      if (m === 8 && t === 0) return ["حاضر", "در انتظار", "مرخصی"][i % 3];
      if (m === 5) return i < 2 ? "پرداخت شده" : "سررسید";
      if (m === 6) return ["در بررسی", "ارسال شده", "تسویه شده"][i % 3];
    }
    if (m === 9 && k === "حداقل") return i % 3 === 0 ? "۳۰" : "۱۲";
    if (m === 8 && t === 8 && ["آزاد", "فرانشیز", "سهم بیمه"].includes(k))
      return ["۴۰٪", "۲۰٪", "۳۰٪"][["آزاد", "فرانشیز", "سهم بیمه"].indexOf(k)];
    if (m === 5 && t === 4)
      return k === "قسط"
        ? fa(i + 1)
        : k === "مبلغ"
          ? "۳٬۰۰۰٬۰۰۰"
          : ["۱۴۰۵/۰۷/۲۱", "۱۴۰۵/۰۸/۲۱", "۱۴۰۵/۰۹/۲۱", "۱۴۰۵/۱۰/۲۱"][i];
    if (m === 1 && t > 0 && k === "بیمار") return names[index];
    return cell(k, i);
  }
  const facet = cols.find((k) =>
    [
      "پزشک",
      "پزشک معالج",
      "وضعیت",
      "بیمه",
      "انبار",
      "روش",
      "سمت",
      "سازمان",
      "مسئول",
      "گروه",
      "نوع",
    ].includes(k),
  );
  const source = range(
    m === 5 && t === 4 ? 4 : order ? 6 : appt ? 6 : 12,
  ).filter((i) => !order || t !== 1 || [0, 3].includes(i));
  let rows = source.filter(
    (i) =>
      (!filter || value(facet, i) === filter) &&
      cols.some((k) => value(k, i).includes(fa(q.trim()))),
  );
  if (sort) rows.reverse();
  const detail = (i) => {
    if (m === 1 && t === 0) return pick(i);
    let fields = forms[key] || forms[m] || cols.join("|");
    open(
      sections[m].tabs[t] + " • " + value(cols[0], i),
      fields,
      i,
      appt
        ? "appointment"
        : order
          ? "lab"
          : m === 5 && t === 4
            ? "due"
            : m === 6 && t === 1
              ? "claim"
              : "view",
    );
  };
  return (
    <Panel cls="list">
      <div className="tools">
        <div className="search">
          <Search />
          <input
            placeholder="جست‌وجو در فهرست…"
            value={q}
            onChange={(e) => {
              Q(e.target.value);
              R(0);
            }}
          />
        </div>
        {facet && (
          <select
            aria-label={"فیلتر " + facet}
            value={filter}
            onChange={(e) => {
              H(e.target.value);
              R(0);
            }}
          >
            <option value="">همه • {facet}</option>
            {[...new Set(source.map((i) => value(facet, i)))].map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
        )}
        <button onClick={() => B(!sort)}>
          <SlidersHorizontal />
          {sort ? "ترتیب معکوس" : "ترتیب پیش‌فرض"}
        </button>
        {appt && <b>{fa(day)} آذر</b>}
        {m === 5 && t === 4 && (
          <button
            className="primary"
            onClick={() => open("پرداخت همه اقساط", "روش|شماره پیگیری")}
          >
            پرداخت همه
          </button>
        )}
      </div>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              {cols.map((k) => (
                <th key={k}>{k}</th>
              ))}
              <th>جزئیات</th>
            </tr>
          </thead>
          <tbody>
            {rows.slice(page * 7, page * 7 + 7).map((i) => (
              <tr key={i}>
                {cols.map((k, j) => (
                  <td key={k}>
                    {k === "وضعیت" ? (
                      <Tag>{value(k, i)}</Tag>
                    ) : k === "نام و نام خانوادگی" || k === "بیمار" ? (
                      <button
                        className="name"
                        onClick={() => pick(names.indexOf(value(k, i)))}
                      >
                        <Avatar i={names.indexOf(value(k, i))} />
                        {value(k, i)}
                      </button>
                    ) : j === 0 ? (
                      <button className="link" onClick={() => detail(i)}>
                        {value(k, i)}
                      </button>
                    ) : (
                      value(k, i)
                    )}
                  </td>
                ))}
                <td>
                  <button
                    aria-label={"جزئیات ردیف " + fa(i + 1)}
                    onClick={() => detail(i)}
                  >
                    <Ellipsis />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!rows.length && (
        <p className="empty">
          موردی پیدا نشد. عبارت جست‌وجو یا فیلتر را تغییر دهید.
        </p>
      )}
      <footer>
        <small>
          {fa(rows.length)} مورد{" "}
          {m >= 5 && m <= 10 ? "‌ · ‌ مبالغ به ریال" : ""}
        </small>
        <div className="row">
          <button
            aria-label="قبلی"
            disabled={!page}
            onClick={() => R(page - 1)}
          >
            <ChevronRight />
          </button>
          {fa(page + 1)}
          <button
            aria-label="بعدی"
            disabled={(page + 1) * 7 >= rows.length}
            onClick={() => R(page + 1)}
          >
            <ChevronLeft />
          </button>
        </div>
      </footer>
    </Panel>
  );
}
function Studio() {
  const [route, set] = useState([0, 0]),
    [index, I] = useState(0),
    [modal, M] = useState(null),
    [collapsed, C] = useState(false),
    [day, D] = useState(21),
    [query, Q] = useState(""),
    [toast, T] = useState(""),
    [period, P] = useState(0);
  let [m, t] = route,
    key = m + "." + t,
    { title, tabs } = sections[m],
    tab = tabs[t],
    isAppt = m === 2 && t < 3;
  function open(title, list, index, kind = "form") {
    M({ title, list, index, kind });
  }
  function go(a, b = 0, newPatient = false) {
    if (a === 2) D(21);
    set([a, b]);
    M(null);
    Q("");
    document.querySelector("main")?.scrollTo(0, 0);
    if (newPatient) open("تشکیل پرونده", patientFields);
  }
  function pick(i, redirect = true) {
    I(i);
    if (redirect) go(1, 1);
  }
  useEffect(() => {
    const fn = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "k") {
        e.preventDefault();
        M({ kind: "search", title: "جست‌وجوی سریع" });
      }
    };
    window.addEventListener("keydown", fn);
    return () => window.removeEventListener("keydown", fn);
  }, []);
  useEffect(() => {
    if (!toast) return;
    const id = setTimeout(() => T(""), 2800);
    return () => clearTimeout(id);
  }, [toast]);
  function preview() {
    M(null);
    T("پیش‌نمایش پایان یافت. اطلاعات ذخیره نشد.");
  }
  const actions = [
    "نوبت جدید",
    "پرونده جدید",
    "نوبت جدید",
    "جلسه جدید",
    "ارسال به لابراتوار",
    "دریافت وجه",
    "ثبت خدمت",
    "ثبت هزینه",
    "شیفت جدید",
    "کالای جدید",
    "چاپ گزارش",
    "چاپ برگه",
    "ویرایش اطلاعات",
    "",
  ];
  const action = () => {
    if (m === 10 || m === 11) return window.print();
    if (!m || isAppt)
      return open("نوبت جدید", forms["2.0"], undefined, "newAppointment");
    if (m === 3) return open("جلسه جدید", "بیمار|پزشک|تاریخ|ساعت|یادداشت");
    if (m === 5)
      return t === 0
        ? open("دریافت وجه", "بیمار|مبلغ|روش|شماره پیگیری")
        : go(5, 0);
    open(
      actions[m],
      forms[m + ".0"] || forms[m] || spec[m === 7 ? "7.3" : m + ".0"],
    );
  };
  const table = <List {...{ m, t, index, pick, open, day }} key={key + day} />;
  const patient = <Patient {...{ index, pick, go }} />;
  function body() {
    if (!m) return <Home {...{ go, pick }} />;
    if (m === 1 && t === 1)
      return (
        <>
          {patient}
          <div className="split">
            <Panel
              title="اطلاعات پایه"
              action={
                <button
                  onClick={() => open("ویرایش پرونده", patientFields, index)}
                >
                  ویرایش
                </button>
              }
            >
              <Fields list={patientFields} index={index} edit />
            </Panel>
            <div className="stack">
              <Panel title="پیوندهای پرونده">
                {[
                  [2, "نوبت‌ها"],
                  [3, "درمان و چارت"],
                  [5, "پرداخت و اقساط"],
                  [6, "بیمه"],
                  [11, "اسناد و چاپ"],
                ].map(([a, l]) => (
                  <button key={a} className="notice" onClick={() => go(a)}>
                    {l}
                    <ChevronLeft />
                  </button>
                ))}
              </Panel>
              <Panel title="آخرین مراجعه">
                <p>۱۸ آذر ۱۴۰۵ • معاینه</p>
                <Tag>تکمیل شده</Tag>
              </Panel>
            </div>
          </div>
        </>
      );
    if (isAppt && t === 1)
      return (
        <>
          <Panel title="هفتهٔ ۲۱ تا ۲۷ آذر">
            <div className="week">
              {[
                "شنبه",
                "یکشنبه",
                "دوشنبه",
                "سه‌شنبه",
                "چهارشنبه",
                "پنجشنبه",
                "جمعه",
              ].map((l, i) => (
                <div key={l}>
                  <button
                    aria-pressed={day === 21 + i}
                    onClick={() => D(21 + i)}
                  >
                    {l} ‌{fa(21 + i)}
                  </button>
                  {i === 6 ? (
                    <small>تعطیل</small>
                  ) : (
                    range(3).map((j) => (
                      <button
                        key={j}
                        onClick={() =>
                          open("نوبت " + l, forms["2.0"], i + j, "appointment")
                        }
                      >
                        <bdi>{cell("ساعت", j * 3)}</bdi>
                        {names[i + j]}
                      </button>
                    ))
                  )}
                </div>
              ))}
            </div>
          </Panel>
          {day !== 27 ? (
            table
          ) : (
            <Panel title="جمعه ۲۷ آذر">مطب تعطیل است.</Panel>
          )}
        </>
      );
    if (isAppt)
      return t === 0 ? (
        <div className="agenda">
          {table}
          <Calendar day={day} setDay={D} />
        </div>
      ) : (
        <>
          <Calendar day={day} setDay={D} week={t === 1} />
          {table}
        </>
      );
    if (m === 3 && t < 2)
      return (
        <>
          {patient}
          <Dental chart={t === 1} open={open} />
        </>
      );
    if (m === 5 && [0, 2, 3].includes(t))
      return (
        <>
          {patient}
          <Pay tab={t} open={open} />
        </>
      );
    if (m === 11)
      return (
        <>
          {patient}
          <div className="split">
            <article className="paper">
              <header>
                <Tooth />
                <h2>مطب دکتر سعادت</h2>
                <small>نمونه چاپ</small>
              </header>
              <h2>{tab}</h2>
              <p>
                {names[index]} ‌ • ‌ پرونده {fa(1842 - index)}
              </p>
              <p>{today}</p>
              {t === 3 ? (
                <p>نوبت ساعت ۱۴:۱۵ ‌ | ‌ {docs[index % 3]}</p>
              ) : t === 5 ? (
                <Bill
                  lines={["پرداخت کارت‌خوان", "دریافت کل"]}
                  amounts={[5000000, 5000000]}
                />
              ) : (
                <dl>
                  {(t === 4
                    ? ["پزشک", "آخرین مراجعه", "بیمه"]
                    : t === 6
                      ? ["دوره", "حقوق", "کسورات"]
                      : ["پزشک", "خدمت", "دندان", "تاریخ"]
                  ).map((k) => (
                    <div key={k}>
                      <dt>{k}</dt>
                      <dd>{cell(k, index)}</dd>
                    </div>
                  ))}
                </dl>
              )}
              <footer>مهر و امضا</footer>
            </article>
            <Panel title="گزینه‌های چاپ">
              <label>
                قطع کاغذ
                <select
                  onChange={(e) =>
                    (document.querySelector(".paper").style.maxWidth =
                      e.target.value)
                  }
                >
                  <option value="100%">A4</option>
                  <option value="70%">A5</option>
                </select>
              </label>
              <p>برای بررسی چاپ فقط از اطلاعات نمونه استفاده شده است.</p>
              <button className="primary" onClick={action}>
                <Printer />
                پیش‌نمایش چاپ
              </button>
            </Panel>
          </div>
        </>
      );
    if (key === "12.7")
      return (
        <Panel title="ماتریس دسترسی نمونه">
          <label>
            نقش
            <select
              key={index}
              onChange={(e) => I(+e.target.value)}
              defaultValue={index % 3}
            >
              {["مدیر", "منشی", "پزشک"].map((l, i) => (
                <option key={l} value={i}>
                  {l}
                </option>
              ))}
            </select>
          </label>
          <div className="scroll">
            <table key={index}>
              <thead>
                <tr>
                  {["بخش", "مشاهده", "ایجاد", "ویرایش", "چاپ"].map((x) => (
                    <th key={x}>{x}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {sections.slice(0, 12).map(({ title }, i) => (
                  <tr key={title}>
                    <td>{title}</td>
                    {range(4).map((n) => (
                      <td key={n}>
                        <input
                          aria-label={
                            title + ["مشاهده", "ایجاد", "ویرایش", "چاپ"][n]
                          }
                          type="checkbox"
                          defaultChecked={
                            index % 3 === 0 ||
                            (index % 3 === 1 &&
                              [1, 2, 3, 5].includes(i) &&
                              (n !== 2 || i < 3)) ||
                            (index % 3 === 2 &&
                              [1, 2, 3].includes(i) &&
                              n === 0)
                          }
                        />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      );
    if (key === "12.1")
      return (
        <Panel title="نمایش پرونده">
          <p>پوستهٔ سرمه‌ای و یاسی</p>
          <label>
            شماره‌گذاری دندان
            <select>
              <option>FDI</option>
              <option>Palmer</option>
            </select>
          </label>
        </Panel>
      );
    if (key === "7.0")
      return (
        <>
          <Stats
            items={[
              ["دریافت بیمار", "۶۳٬۰۰۰٬۰۰۰", Wallet, "ریال"],
              ["وصول بیمه", "۱۳٬۰۰۰٬۰۰۰", ShieldCheck, "ریال"],
              ["هزینه‌ها", "۸٬۰۰۰٬۰۰۰", ArrowDownLeft, "ریال"],
              ["خالص دریافتی", "۶۸٬۰۰۰٬۰۰۰", ChartPie, "ریال"],
            ]}
          />
          <Panel title="روند وصول هفته">
            <Trend period={0} />
          </Panel>
          {table}
        </>
      );
    if (m === 13 || key === "12.0")
      return (
        <div className="split">
          <Panel title={tab}>
            <Fields list={forms[key]} />
            <button
              className="primary"
              onClick={() => (m === 13 && t === 0 ? go(0) : preview())}
            >
              {t === 5 ? "تلاش دوباره" : "ادامه"}
            </button>
          </Panel>
          <section className="summary">
            <Tooth />
            <h2>کلینیک دکتر سعادت</h2>
            <p>
              {m === 13
                ? t === 5
                  ? "ارتباط با میزبان قطع است. ثبت و ویرایش تا برقراری اتصال غیرفعال است."
                  : t === 6
                    ? "ورود موقتاً قفل شده است. برای بازیابی به مدیر مطب مراجعه کنید."
                    : "برای بررسی این صفحه فقط دادهٔ ساختگی وارد کنید."
                : "مشخصات سربرگ اسناد و رسیدها"}
            </p>
          </section>
        </div>
      );
    return (
      <>
        {((m === 1 && t > 1) ||
          m === 3 ||
          (m === 5 && t === 4) ||
          key === "7.2") &&
          patient}
        {(m === 10 || key === "7.0") && (
          <Panel
            title={tab}
            action={
              <select
                aria-label="دوره"
                value={period}
                onChange={(e) => P(+e.target.value)}
              >
                <option value="0">هفت روز اخیر</option>
                <option value="1">سال جاری</option>
              </select>
            }
          >
            {[0, 4, 6].includes(t) ? (
              <Trend period={period} />
            ) : (
              <Fields list={"از تاریخ|تا تاریخ" + (t === 1 ? "|پزشک" : "")} />
            )}
          </Panel>
        )}
        {m === 9 && t > 1 && t < 6 && (
          <Panel title={tab}>
            <Fields list={spec[key]} />
            <button className="primary" onClick={preview}>
              بررسی گردش
            </button>
          </Panel>
        )}
        {t > 0 &&
          ![10, 11].includes(m) &&
          !["1.4", "12.9", "5.4"].includes(key) && (
            <div className="row">
              <button
                onClick={() =>
                  open(tab, forms[key] || spec[key] || forms[m] || spec[m])
                }
              >
                <Plus />
                {{
                  12.8: "تهیه نسخه پشتیبان",
                  "12.10": "بستن روز کاری",
                  2.3: "افزودن به انتظار",
                  4.1: "ثبت پیگیری",
                  6.1: "ایجاد دسته ارسال",
                  8.9: "ثبت تسویه",
                  1.5: "افزودن پیوست",
                }[key] || "ثبت مورد جدید"}
              </button>
            </div>
          )}
        {table}
      </>
    );
  }
  return (
    <div className={collapsed ? "app slim" : "app"}>
      <aside>
        <div className="brand">
          <Tooth />
          <div>
            دکتر سعادت<small>مدیریت مطب دندان‌پزشکی</small>
          </div>
        </div>
        <nav>
          {sections.map(({ title }, i) => {
            let Icon = icons[i];
            return (
              <React.Fragment key={title}>
                {[0, 5, 8, 12].includes(i) && (
                  <small>
                    {{ 0: "مطب", 5: "امور مالی", 8: "مدیریت", 12: "سیستم" }[i]}
                  </small>
                )}
                <button
                  title={title}
                  aria-current={m === i ? "page" : undefined}
                  onClick={() => go(i)}
                >
                  <Icon />
                  <span>{title}</span>
                  {i === 4 && <em>۲</em>}
                </button>
              </React.Fragment>
            );
          })}
        </nav>
        <button className="account" onClick={() => go(12, 6)}>
          <span className="avatar">س</span>
          <b>
            دکتر سعادت<small>مدیر مطب</small>
          </b>
          <ChevronLeft />
        </button>
      </aside>
      <div className="shell">
        <div className="bar">
          <button aria-label="تغییر عرض منو" onClick={() => C(!collapsed)}>
            <Menu />
          </button>
          <button
            className="finder"
            onClick={() => M({ kind: "search", title: "جست‌وجوی سریع" })}
          >
            <Search />
            جست‌وجوی بیمار یا بخش… <kbd dir="ltr">Ctrl K</kbd>
          </button>
          <span className="grow" />
          <small className="sample">نسخه نمایشی</small>
          <span className="date">
            <CalendarDays />
            {today}
          </span>
          <button
            aria-label="اعلان‌ها"
            onClick={() => M({ kind: "alerts", title: "اعلان‌های مطب" })}
          >
            <Bell />
          </button>
        </div>
        <main>
          <div className="heading">
            <div>
              <small>
                {!m ? "خوش آمدید، دکتر سعادت" : title + " ‌ / ‌ " + tab}
              </small>
              <h1>{m ? title : "نمای امروز مطب"}</h1>
            </div>
            {actions[m] && (
              <button className="primary" onClick={action}>
                {m === 10 || m === 11 ? <Printer /> : <Plus />}
                {actions[m]}
              </button>
            )}
          </div>
          {m !== 0 && (
            <div className="tabs">
              {tabs.map((x, i) => (
                <button key={x} aria-pressed={i === t} onClick={() => go(m, i)}>
                  {x}
                </button>
              ))}
            </div>
          )}
          <div key={key + ":" + index} className="stack">
            {body()}
          </div>
        </main>
      </div>
      {modal && (
        <Dialog title={modal.title} close={() => M(null)}>
          {modal.kind === "search" ? (
            <>
              <input
                aria-label="جست‌وجوی سریع"
                placeholder="نام بیمار یا بخش"
                value={query}
                onChange={(e) => Q(e.target.value)}
              />
              {[...names, ...sections.map((s) => s.title)].map(
                (s, i) =>
                  s.includes(query) && (
                    <button
                      key={i}
                      className="notice"
                      onClick={() =>
                        i < names.length ? pick(i) : go(i - names.length)
                      }
                    >
                      {s}
                      <ChevronLeft />
                    </button>
                  ),
              )}
            </>
          ) : modal.kind === "alerts" ? (
            <>
              <button className="notice" onClick={() => go(4, 1)}>
                دیرکرد لابراتوار <ChevronLeft />
              </button>
              <button className="notice" onClick={() => go(5, 4)}>
                سررسید اقساط <ChevronLeft />
              </button>
            </>
          ) : (
            <>
              <small>اطلاعات تمرینی • بدون ذخیره‌سازی</small>
              {modal.kind === "newAppointment" && (
                <button
                  onClick={() =>
                    M({
                      ...modal,
                      list: modal.list.startsWith("بیمار")
                        ? modal.list.replace(
                            "بیمار",
                            "نام|نام خانوادگی|تلفن همراه",
                          )
                        : forms["2.0"],
                    })
                  }
                >
                  {modal.list.startsWith("بیمار")
                    ? "مراجع بدون پرونده"
                    : "انتخاب از پرونده‌ها"}
                </button>
              )}
              <Fields
                key={modal.list}
                list={modal.list}
                index={modal.index}
                edit={modal.index != null}
              />
              <div className="row">
                {modal.kind === "appointment" && (
                  <>
                    <button onClick={() => open("لغو نوبت", "دلیل لغو")}>
                      لغو نوبت
                    </button>
                    <button
                      onClick={() => open("جابه‌جایی نوبت", "تاریخ|ساعت|پزشک")}
                    >
                      جابه‌جایی
                    </button>
                  </>
                )}
                {modal.kind === "lab" && t !== 2 && (
                  <button
                    onClick={() =>
                      open("دریافت از لابراتوار", "تاریخ دریافت|توضیحات")
                    }
                  >
                    ثبت دریافت
                  </button>
                )}
                {modal.kind === "due" && modal.index >= 2 && (
                  <button
                    onClick={() => open("پرداخت قسط", "روش|شماره پیگیری")}
                  >
                    پرداخت قسط
                  </button>
                )}
                {modal.kind === "claim" && (
                  <button
                    onClick={() => open("بررسی کسورات", "مبلغ کسورات|علت")}
                  >
                    ثبت کسورات
                  </button>
                )}
                <button className="primary" onClick={preview}>
                  <Check />
                  پایان پیش‌نمایش
                </button>
              </div>
            </>
          )}
        </Dialog>
      )}
      {toast && <div role="status">{toast}</div>}
    </div>
  );
}
createRoot(document.getElementById("root")).render(<Studio />);
