import test,{afterEach,mock} from 'node:test';
import assert from 'node:assert/strict';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';

let grants:string[]=[];
let policyWrites=0;
let retiredScheduleCalls=0;
let withCalendar=false;
const { ApiError } = await import('../api/client');
mock.module('../api/client',{namedExports:{
  ApiError,
  formatApiError:(_:unknown,message:string)=>message,
  apiRequest:async(path:string,opts?:{method:string;body:string})=>{
    if(path.endsWith('/backup-status/'))return {available:true,count:2,latest_modified:null};
    if(path.includes('/calendar/month/'))return withCalendar?{
      package:{package_version:'v1'},days:[{jalali_date:'1405-01-01',is_official_holiday:true,events:[{title:'نوروز'}]}],
    }:{package:null,days:[]};
    if(path.includes('/schedules/')){retiredScheduleCalls++;throw new Error('retired doctor hours route');}
    if(path.endsWith('/scheduling-policy/')){
      if(opts?.method==='PATCH'){policyWrites++;return JSON.parse(opts.body);}
      return {default_duration_minutes:15,allow_on_non_working_days:false};
    }
    throw new Error('unexpected request');
  },
}});
let theme='royal-navy';
let notation='fdi';
mock.module('../api/preferences',{namedExports:{preferencesApi:{
  get:async()=>({theme}),dental:async()=>({notation}),
  theme:async(value:string)=>({theme:theme=value}),
  notation:async(value:string)=>({notation:notation=value}),
}}});

let readOnly=false;
let optionRows:Array<{id:number;category:string;value:string;label:string;is_active:boolean;sort_order:number}>=[];
let listCalls=0;
let writes=0;
const profile={name:'مطب تست',responsible_doctor_name:'پزشک تست',address:'',phone_number:'',timezone:'Asia/Tehran'};
mock.module('../context/ClinicContext',{namedExports:{useClinic:()=>({currentUser:{apiPermissionCodes:grants,authorizationSource:'api'},updateOwnToothNumberDisplay:async(value:string)=>{notation=value;return true;}})}});
mock.module('../context/ClinicNavigationContext',{namedExports:{useClinicNavigation:()=>({setActiveModule:()=>{}}),useClinicNavigationOptional:()=>undefined}});
mock.module('../components/auth/ApiLicenseActivation',{namedExports:{useApiLicenseStatus:()=>({read_only:readOnly})}});
mock.module('../api/settings',{namedExports:{
  CLINIC_PROFILE_CHANGED:'clinic:profile-changed',
  clinicProfileApi:{get:async()=>profile,update:async(input:typeof profile)=>({...profile,...input})},
  organizationsApi:{list:async()=>({count:0,next:null,previous:null,results:[]})},
}});
mock.module('../api/patients',{namedExports:{patientOptionsApi:{
  list:async()=>{listCalls++;return optionRows;},
  create:async(input:{category:string;value:string;label:string})=>{writes++;const row={...input,id:writes,is_active:true,sort_order:0};optionRows=[...optionRows,row];return row;},
  update:async(id:number,input:Partial<{label:string;is_active:boolean}>)=>{writes++;optionRows=optionRows.map(row=>row.id===id?{...row,...input}:row);return optionRows.find(row=>row.id===id);},
}}});
let userWrites=0;
let userReads=0;
const existingUser={id:1,username:'operator',first_name:'کاربر',last_name:'آزمایشی',account_status:'active',is_active:true,is_locked:false,must_change_password:false,roles:[],last_login:null};
mock.module('../api/identityAdmin',{namedExports:{
  identityAdminApi:{
    users:async()=>{userReads++;return {count:1,next:null,previous:null,results:[existingUser]};},
    createUser:async(input:{username:string;first_name:string;last_name:string;password:string})=>{userWrites++;return {...existingUser,...input};},
    resetPassword:async()=>{userWrites++;},
  },
  allAdminRoles:async()=>[],
}});
const {ApiSettingsPage}=await import('./ApiSettingsPage');
const {CalendarPanel}=await import('./SettingsOperations');
afterEach(()=>{cleanup();localStorage.removeItem('saadat.clinic.appearance');delete document.documentElement.dataset.dashboardTheme;delete document.documentElement.dataset.theme;document.documentElement.classList.remove('dark');grants=[];readOnly=false;optionRows=[];listCalls=0;writes=0;userReads=0;userWrites=0;retiredScheduleCalls=0;policyWrites=0;withCalendar=false;});
test('settings does not access catalogs without permission',async()=>{
  render(<ApiSettingsPage/>);
  assert.ok(await screen.findByText('بنفش سلطنتی روشن'));
  assert.equal(screen.queryByText('مشخصات مطب'),null);
  assert.equal(listCalls,0);
});
test('manager can add and deactivate a persistent patient catalog option',async()=>{
  grants=['settings.manage'];
  render(<ApiSettingsPage/>);
  fireEvent.click(screen.getByRole('button',{name:'فهرست‌های پایه'}));
  await screen.findByText(/گزینه‌ای تعریف نشده است/);
  fireEvent.change(screen.getByLabelText('عنوان گزینه جدید'),{target:{value:'مجرد'}});
  fireEvent.click(screen.getByRole('button',{name:'افزودن گزینه'}));
  await screen.findByText('مجرد');
  assert.equal(optionRows[0].category,'marital_status');
  assert.equal(writes,1);
  fireEvent.click(screen.getByRole('button',{name:'غیرفعال کردن'}));
  await waitFor(()=>assert.equal(optionRows[0].is_active,false));
  assert.ok(await screen.findByRole('button',{name:'فعال کردن'}));
  assert.equal(writes,2);
});
test('read-only license permits reading options without exposing writes',async()=>{
  grants=['settings.manage'];readOnly=true;
  render(<ApiSettingsPage/>);
  fireEvent.click(screen.getByRole('button',{name:'فهرست‌های پایه'}));
  await screen.findByText(/گزینه‌ای تعریف نشده است/);
  assert.equal(screen.queryByRole('button',{name:'افزودن گزینه'}),null);
  assert.equal(writes,0);
});

test('users panel is available with only users.manage permission',async()=>{
  grants=['users.manage'];
  render(<ApiSettingsPage/>);
  await screen.findByText('operator');
  assert.equal(userReads,1);
  assert.equal(screen.queryByRole('button',{name:'نقش‌ها و مجوزها'}),null);
  fireEvent.click(screen.getByRole('button',{name:'ایجاد کاربر'}));
  fireEvent.change(screen.getByLabelText('نام کاربری'),{target:{value:'new_operator'}});
  fireEvent.change(screen.getByLabelText('نام',{exact:true}),{target:{value:'کاربر'}});
  fireEvent.change(screen.getByLabelText('نام خانوادگی',{exact:true}),{target:{value:'جدید'}});
  fireEvent.change(screen.getByLabelText('رمز اولیه'),{target:{value:'weak'}});
  fireEvent.click(screen.getByRole('button',{name:'ذخیره'}));
  assert.match(screen.getByRole('alert').textContent||'',/حداقل ۸/);
  assert.equal(userWrites,0);
  fireEvent.change(screen.getByLabelText('رمز اولیه'),{target:{value:'Some-test-pass-128'}});
  fireEvent.change(screen.getByLabelText('تکرار رمز'),{target:{value:'Some-test-pass-128'}});
  fireEvent.click(screen.getByRole('button',{name:'ذخیره'}));
  await screen.findByText(/حساب ایجاد شد/);
  assert.equal(userWrites,1);
});
test('password reset requires explicit confirmation',async()=>{
  grants=['users.manage'];
  render(<ApiSettingsPage/>);
  await screen.findByText('operator');
  fireEvent.click(screen.getByRole('button',{name:'بازنشانی رمز'}));
  fireEvent.change(screen.getByLabelText('رمز اولیه'),{target:{value:'Some-test-pass-128'}});
  fireEvent.change(screen.getByLabelText('تکرار رمز'),{target:{value:'Some-test-pass-128'}});
  fireEvent.click(screen.getByRole('button',{name:'ذخیره'}));
  assert.match(screen.getByRole('alert').textContent||'',/تأیید/);
  assert.equal(userWrites,0);
  fireEvent.click(screen.getByRole('checkbox'));
  fireEvent.click(screen.getByRole('button',{name:'ذخیره'}));
  await screen.findByText('تغییر حساب ذخیره شد.');
  assert.equal(userWrites,1);
});
test('read-only settings never shows account mutation buttons',async()=>{
  grants=['users.manage'];readOnly=true;
  render(<ApiSettingsPage/>);
  await screen.findByText('operator');
  assert.equal(screen.queryByRole('button',{name:'ایجاد کاربر'}),null);
  assert.equal(screen.queryByRole('button',{name:'بازنشانی رمز'}),null);
  assert.equal(userWrites,0);
});

test('global appearance persists locally without changing server preference or dental notation',async()=>{
  theme='dark';
  notation='fdi';
  const page=render(<ApiSettingsPage/>);
  await screen.findByText('بنفش سلطنتی روشن');
  const dark=screen.getByRole('button',{name:/سرمه‌ای تیره/});
  fireEvent.click(dark);
  assert.equal(document.documentElement.dataset.dashboardTheme,'midnight');
  assert.equal(document.documentElement.classList.contains('dark'),true);
  assert.equal(localStorage.getItem('saadat.clinic.appearance'),'midnight');
  const control=await screen.findByRole('button',{name:'Palmer'});
  await waitFor(()=>assert.equal((control as HTMLButtonElement).disabled,false));
  fireEvent.click(control);
  await waitFor(()=>assert.equal(notation,'palmer'));
  assert.equal(theme,'dark');
  page.unmount();
  render(<ApiSettingsPage/>);
  await waitFor(()=>assert.equal(screen.getByRole('button',{name:'Palmer'}).getAttribute('aria-pressed'),'true'));
  assert.equal(screen.getByRole('button',{name:/سرمه‌ای تیره/}).getAttribute('aria-pressed'),'true');
  fireEvent.click(screen.getByRole('button',{name:/بنفش سلطنتی روشن/}));
  assert.equal(document.documentElement.dataset.dashboardTheme,'royal');
  assert.equal(document.documentElement.classList.contains('dark'),false);
  assert.equal(theme,'dark');
});
test('doctor-only manager edits inside settings without a modal',async()=>{
  grants=['workforce.manage'];
  render(<ApiSettingsPage/>);
  fireEvent.click(await screen.findByRole('button',{name:'افزودن پزشک'}));
  assert.ok(screen.getByText('تعریف پزشک جدید'));
  assert.equal(screen.queryByRole('dialog'),null);
});
test('catalog search and order edit keep stable option values',async()=>{
  grants=['settings.manage'];
  optionRows=[{id:5,category:'marital_status',value:'single',label:'مجرد',is_active:true,sort_order:3}];
  render(<ApiSettingsPage/>);
  fireEvent.click(screen.getByRole('button',{name:'فهرست‌های پایه'}));
  await screen.findByText('مجرد');
  const search=screen.getByLabelText('جستجو در فهرست');
  fireEvent.change(search,{target:{value:'متأهل'}});
  assert.equal(screen.queryByText('مجرد'),null);
  fireEvent.change(search,{target:{value:''}});
  fireEvent.click(screen.getByRole('button',{name:'ویرایش'}));
  fireEvent.change(screen.getByLabelText('ترتیب نمایش'),{target:{value:'12'}});
  fireEvent.click(screen.getByRole('button',{name:'ذخیره عنوان'}));
  await screen.findByText('گزینه ذخیره شد.');
  assert.equal(optionRows[0].sort_order,12);
  assert.equal(optionRows[0].value,'single');
});

test('holiday events and policy validation respect confirmation',async()=>{
  grants=['appointments.calendar.read','appointments.schedule.read','appointments.schedule.manage'];
  withCalendar=true;
  render(<CalendarPanel grants={grants} readOnly={readOnly}/>);
  await screen.findByText(/نوروز/);
  const duration=await screen.findByLabelText('مدت پیش‌فرض نوبت به دقیقه');
  const save=screen.getByRole('button',{name:'ذخیره سیاست'}) as HTMLButtonElement;
  const consent=screen.getByLabelText(/اعمال این سیاست/);
  assert.ok(save.disabled);
  fireEvent.change(duration,{target:{value:'481'}});
  fireEvent.click(consent);
  fireEvent.click(save);
  assert.match(screen.getByRole('alert').textContent||'',/۴۸۰/);
  assert.equal(policyWrites,0);
  fireEvent.change(duration,{target:{value:'20'}});
  assert.ok(save.disabled);
  fireEvent.click(consent);
  fireEvent.click(save);
  await screen.findByText('سیاست ساعات کاری ذخیره شد.');
  assert.equal(policyWrites,1);
});
test('read-only calendar distinguishes missing package from no holidays',async()=>{
  grants=['appointments.calendar.read','appointments.calendar.manage','appointments.schedule.read','appointments.schedule.manage'];
  withCalendar=false;readOnly=true;
  render(<ApiSettingsPage/>);
  await screen.findByText(/تعطیلات نامشخص/);
  assert.equal(document.querySelector('input[type=file]'),null);
  assert.equal(screen.queryByRole('button',{name:'ذخیره سیاست'}),null);
});
test('backup inventory never advertises operational restore',async()=>{
  grants=['settings.manage'];
  render(<ApiSettingsPage/>);
  fireEvent.click(screen.getByRole('button',{name:'پشتیبان‌گیری'}));
  await screen.findByText(/تعداد فایل‌های پشتیبان موجود/);
  assert.equal(screen.queryByRole('button',{name:/بازیابی/}),null);
});

test('settings never show or request retired doctor hours even with old grants',async()=>{
  grants=['appointments.calendar.read','appointments.schedule.read','appointments.schedule.manage','doctors.read'];
  render(<CalendarPanel grants={grants} readOnly={false}/>);
  await screen.findByText('سیاست ساعات کاری و نوبت‌دهی');
  assert.equal(screen.queryByText(/برنامه کاری پزشکان|خارج از ساعات کاری/),null);
  assert.equal(retiredScheduleCalls,0);
  const {additionalClinicFeatures}=await import('../utils/additionalClinicFeatures');
  assert.deepEqual(additionalClinicFeatures(['appointments.schedule.read']),[]);
});
