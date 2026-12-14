// Design fixtures only. Amounts are in millions of Rial. No clinic records.
import { docs } from "./catalog";

const services = ["ترمیم کامپوزیت", "درمان ریشه", "جرم‌گیری", "روکش دندان", "کشیدن دندان", "سایر درمان‌ها"];
const clinical = {
  week: {
    doctorCounts: [38, 29, 19], doctorPatients: [31, 24, 16], serviceCounts: [26, 18, 14, 11, 7, 10],
    payMix: [179, 29, 13, 9], organization: [7, 42], patients: [32, 71], appointments: [104, 78, 16, 10], installments: [14, 36],
    claims: [6, 92, 6], accounting: [87, 5], shifts: [28, 2], inventory: [19, 34],
    lab: [12, 9], documents: [11], audit: [45, 6],
  },
  month: {
    doctorCounts: [99, 73, 52], doctorPatients: [78, 61, 43], serviceCounts: [68, 46, 37, 28, 18, 27],
    payMix: [387, 66, 29, 23], organization: [19, 128], patients: [83, 171], appointments: [283, 216, 39, 28], installments: [39, 96],
    claims: [16, 248, 19], accounting: [219, 12], shifts: [74, 5], inventory: [55, 92],
    lab: [31, 27], documents: [27], audit: [138, 19],
  },
  quarter: {
    doctorCounts: [411, 294, 254], doctorPatients: [304, 232, 179], serviceCounts: [276, 188, 156, 121, 82, 136],
    payMix: [1527, 236, 123, 112], organization: [74, 463], patients: [299, 681], appointments: [1172, 925, 156, 91], installments: [146, 375],
    claims: [64, 892, 71], accounting: [866, 37], shifts: [294, 16], inventory: [201, 328],
    lab: [127, 110], documents: [97], audit: [513, 66],
  },
};
export const reportGroups = {
  all: "همه",
  clinical: "بیماران و درمان",
  finance: "مالی و بیمه",
  operations: "عملیات مطب",
};
export function getReportPreview(period, patientRevenue, insuranceRevenue) {
  const d = clinical[period];
  const metrics = (labels, values) => labels.map((label, index) => ({label, value: values[index]}));
  const card = (name, group, route, labels, values, snapshot) => ({
    name, group, route, metrics: metrics(labels, values), snapshot,
  });
  const doctors = docs.map((name, i) => ({name, count: d.doctorCounts[i], patients: d.doctorPatients[i]}))
    .sort((a, b) => b.count - a.count);
  const treatments = services.map((name, i) => ({name, count: d.serviceCounts[i], other: i === services.length - 1}))
    .sort((a, b) => Number(a.other) - Number(b.other) || b.count - a.count);
  return {
    doctors, treatments,
    count: d.serviceCounts.reduce((sum, n) => sum + n, 0),
    cards: [
      card("پرونده بیماران", "clinical", [1, 0], ["پروندهٔ جدید", "بیمار دارای درمان"], d.patients),
      card("نوبت‌دهی", "clinical", [2, 0], ["کل نوبت‌ها", "انجام‌شده", "لغوشده", "عدم مراجعه"], d.appointments),
      card("پرداخت و اقساط", "finance", [5, 4], ["دریافتی بیمار (میلیون ریال)", "اقساط پرداخت‌شده", "دریافتی از اقساط (میلیون ریال)"], [patientRevenue, ...d.installments], ["اقساط سررسید امروز", 3]),
      card("بیمه و تعرفه", "finance", [6, 1], ["ارسال به بیمه", "مبلغ ارسالی (میلیون ریال)", "کسورات (میلیون ریال)", "وصول بیمه (میلیون ریال)"], [...d.claims, insuranceRevenue]),
      card("حسابداری", "finance", [7, 0], ["هزینه‌های ثبت‌شده (میلیون ریال)", "تعداد اسناد هزینه"], d.accounting, ["مطالبات باز (میلیون ریال)", 164]),
      card("تفکیک دریافتی‌ها", "finance", [10, 6], ["کارت‌خوان", "واریز بانکی", "نقدی", "تخفیف‌ها · همه به میلیون ریال"], d.payMix),
      card("اقساط سازمان‌ها", "finance", [7, 6], ["اقساط با سررسید در بازه", "مبلغ سررسید (میلیون ریال)"], d.organization),
      card("پرسنل و شیفت‌ها", "operations", [8, 0], ["شیفت ثبت‌شده", "غیبت ثبت‌شده"], d.shifts, ["فیش حقوقی تسویه‌نشده", 3]),
      card("انبار", "operations", [9, 1], ["گردش ثبت‌شدهٔ ورود", "گردش ثبت‌شدهٔ خروج"], d.inventory, ["اقلام زیر حداقل موجودی", 4]),
      card("لابراتوار", "operations", [4, 0], ["کار ارسال‌شده", "کار دریافت‌شده"], d.lab, ["کار دارای دیرکرد", 2]),
      card("اسناد و پیوست‌ها", "operations", [1, 5], ["پیوست‌های بارگذاری‌شده"], d.documents),
      card("ممیزی", "operations", [12, 9], ["تغییر ثبت‌شده", "تغییر دسترسی کاربران"], d.audit),
    ],
  };
}
