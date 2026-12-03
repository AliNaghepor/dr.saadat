import type { Appointment, Doctor, Patient } from "../types/api";
const now = new Date().toISOString();
export const demoUser = { username: "manager", is_superuser: true, account_status: "active" as const, roles: ["clinic_manager"], permissions: ["patients.read","patients.create","appointments.read","appointments.create","doctors.read"] };
export const demoPatients: Patient[] = [
 {id:"p-1001",file_number:"1001",national_id:"0012345678",alternate_identifier:"",first_name:"سارا",last_name:"محمدی",gender:"female",birth_date:"1992-04-12",birth_date_jalali:"۱۳۷۱/۰۱/۲۳",father_name:"حسین",address:"تهران، سعادت‌آباد",landline:"",mobile:"09121234567",occupation:"کارمند",education:"",marital_status:"",referral_source:"معرفی",organization_id:null,organization_name:null,primary_doctor_id:"d-1",primary_doctor:{full_name:"نرگس سعادت",specialty:"دندان‌پزشک عمومی"},created_at:now,updated_at:now},
 {id:"p-1002",file_number:"1002",national_id:"",alternate_identifier:"TMP-1002",first_name:"علی",last_name:"رضایی",gender:"male",birth_date:null,birth_date_jalali:"",father_name:"",address:"تهران، شهرک غرب",landline:"",mobile:"09129876543",occupation:"مهندس",education:"",marital_status:"",referral_source:"اینترنت",organization_id:null,organization_name:null,primary_doctor_id:"d-2",primary_doctor:{full_name:"امیر سعادت",specialty:"درمان ریشه"},created_at:now,updated_at:now},
 {id:"p-1003",file_number:"1003",national_id:"1234567891",alternate_identifier:"",first_name:"مریم",last_name:"کاظمی",gender:"female",birth_date:"1985-09-02",birth_date_jalali:"۱۳۶۴/۰۶/۱۱",father_name:"رضا",address:"تهران، ونک",landline:"",mobile:"09125556677",occupation:"معلم",education:"",marital_status:"",referral_source:"معرفی",organization_id:null,organization_name:null,primary_doctor_id:"d-1",primary_doctor:{full_name:"نرگس سعادت",specialty:"دندان‌پزشک عمومی"},created_at:now,updated_at:now}
];
export const demoDoctors: Doctor[] = [
 {id:"d-1",first_name:"نرگس",last_name:"سعادت",license_number:"D-1024",specialty:"دندان‌پزشک عمومی",phone:"02122000000",email:"",notes:"",is_active:true,created_at:now,updated_at:now},
 {id:"d-2",first_name:"امیر",last_name:"سعادت",license_number:"D-1025",specialty:"درمان ریشه",phone:"02122000001",email:"",notes:"",is_active:true,created_at:now,updated_at:now}
];
export const demoAppointments: Appointment[] = [
 {id:"a-1",appointment_number:"APT-1405-001",patient_id:"p-1001",temporary_patient_info:null,doctor_id:"d-1",doctor:{full_name:"نرگس سعادت",specialty:"دندان‌پزشک عمومی"},appointment_date:"2026-12-03",start_time:"09:00:00",duration_minutes:30,reason:"معاینه و مشاوره",status:"scheduled",followup_status:"pending",rescheduled_to_id:null,created_by_id:1,updated_by_id:1,created_at:now,updated_at:now},
 {id:"a-2",appointment_number:"APT-1405-002",patient_id:"p-1002",temporary_patient_info:null,doctor_id:"d-2",doctor:{full_name:"امیر سعادت",specialty:"درمان ریشه"},appointment_date:"2026-12-03",start_time:"10:30:00",duration_minutes:45,reason:"درمان ریشه",status:"confirmed",followup_status:"pending",rescheduled_to_id:null,created_by_id:1,updated_by_id:1,created_at:now,updated_at:now},
 {id:"a-3",appointment_number:"APT-1405-003",patient_id:"p-1003",temporary_patient_info:null,doctor_id:"d-1",doctor:{full_name:"نرگس سعادت",specialty:"دندان‌پزشک عمومی"},appointment_date:"2026-12-03",start_time:"12:00:00",duration_minutes:30,reason:"ترمیم دندان",status:"scheduled",followup_status:"pending",rescheduled_to_id:null,created_by_id:1,updated_by_id:1,created_at:now,updated_at:now}
];
export const dashboardStats = [
 {label:"نوبت‌های امروز",value:"۱۸",change:"۳ نوبت جدید",icon:"calendar",tone:"blue"},
 {label:"بیماران فعال",value:"۱٬۲۴۸",change:"۲۴ پرونده این ماه",icon:"users",tone:"teal"},
 {label:"درآمد امروز",value:"۴۸٬۶۰۰٬۰۰۰",change:"ریال · نمونه نمایشی",icon:"wallet",tone:"violet"},
 {label:"نیازمند پیگیری",value:"۷",change:"۲ مورد فوری",icon:"bell",tone:"amber"}
] as const;
