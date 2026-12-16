import { useState } from "react";
import DashboardLayout from "../shared/DashboardLayout.jsx";
import { getReportPreview } from "./dashboard-report-fixtures";

const periods = {
  week: { label: "۷ روز", caption: "۱۵ تا ۲۱ آذر ۱۴۰۵", labels: ["۱۵", "۱۶", "۱۷", "۱۸", "۱۹", "۲۰", "۲۱"], patient: [18, 30, 25, 33, 25, 42, 48], insurance: [8, 10, 4, 15, 11, 12, 14] },
  month: { label: "این ماه", caption: "آذر ۱۴۰۵ · تا امروز", labels: ["هفتهٔ ۱", "هفتهٔ ۲", "هفتهٔ ۳"], patient: [103, 158, 221], insurance: [43, 62, 74] },
  quarter: { label: "این فصل", caption: "پاییز ۱۴۰۵ · تا امروز", labels: ["مهر", "آبان", "آذر"], patient: [681, 723, 482], insurance: [241, 252, 179] },
};
const sum = (values) => values.reduce((total, value) => total + value, 0);
export default function ManagementDashboard({ go }) {
  const [key, setPeriod] = useState("week");
  const period = periods[key];
  const patient = sum(period.patient);
  const insurance = sum(period.insurance);
  return <DashboardLayout go={go} demo patient={patient * 1e6} insurance={insurance * 1e6}
    period={{...period, id: key, hasInsurance: true, patient: period.patient.map(n => n * 1e6), insurance: period.insurance.map(n => n * 1e6)}}
    report={getReportPreview(key, patient, insurance)}
    snapshots={{receivables:164e6, treatments_today:8, appointments_left:5, lab_overdue:2, installments_today:3, low_stock:4}}
    controls={Object.entries(periods).map(([id, value]) => <button key={id} aria-pressed={key === id} onClick={() => setPeriod(id)}>{value.label}</button>)} />;
}
