import {apiRequest} from './client';
import type {ApiPage} from './patients';
export const CLINIC_PROFILE_CHANGED='clinic:profile-changed';
export type ClinicProfile={name:string;responsible_doctor_name:string;address:string;phone_number:string;timezone:string};
export type Organization={id:number;name:string;code:string;phone:string;address:string;contact_person:string;notes:string;is_active:boolean;patient_count:number};
export type OrganizationInput=Pick<Organization,'name'|'code'|'phone'|'address'|'contact_person'|'notes'|'is_active'>;
export const clinicProfileApi={
  get:()=>apiRequest<ClinicProfile>('api/v1/clinic/profile/'),
  update:(input:Omit<ClinicProfile,'timezone'>)=>apiRequest<ClinicProfile>('api/v1/clinic/profile/',{method:'PATCH',body:JSON.stringify(input)}),
};
export const organizationsApi={
  list:(page:number,q:string)=>apiRequest<ApiPage<Organization>>('api/v1/organizations/?'+new URLSearchParams({page:String(page),page_size:'20',include_inactive:'true',q})),
  create:(input:OrganizationInput)=>apiRequest<Organization>('api/v1/organizations/',{method:'POST',body:JSON.stringify(input)}),
  update:(id:number,input:Partial<OrganizationInput>)=>apiRequest<Organization>('api/v1/organizations/'+id+'/',{method:'PATCH',body:JSON.stringify(input)}),
};
