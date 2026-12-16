import {apiRequest} from './client';
import type {ApiPage} from './patients';

export type AdminUser={id:number;username:string;first_name:string;last_name:string;account_status:'active'|'inactive'|'locked';is_active:boolean;is_locked:boolean;must_change_password:boolean;roles:string[];last_login:string|null};
export type AdminRole={id:number;code:string;name:string;is_active:boolean;permissions:string[]};
export type PermissionItem={id:number;code:string;description:string};
export type AuditRow={event_id:string;actor_username:string|null;action:string;module:string;object_type:string;object_id:string;occurred_at:string;outcome:string;description:string;before_data:unknown;after_data:unknown};
const root='api/v1/admin/identity/';
function json<T>(path:string,method:string,input?:unknown):Promise<T>{return apiRequest<T>(root+path,{method,body:input===undefined?undefined:JSON.stringify(input)});}
export const identityAdminApi={
  users:(page:number)=>apiRequest<ApiPage<AdminUser>>(root+'users/?page='+page+'&page_size=20'),
  roles:(page:number)=>apiRequest<ApiPage<AdminRole>>(root+'roles/?page='+page+'&page_size=50'),
  permissions:()=>apiRequest<PermissionItem[]>(root+'permissions/'),
  createUser:(input:{username:string;first_name:string;last_name:string;password:string})=>json<AdminUser>('users/','POST',input),
  updateUser:(id:number,input:{first_name:string;last_name:string})=>json<AdminUser>('users/'+id+'/','PATCH',input),
  assignRoles:(id:number,role_ids:number[])=>json<AdminUser>('users/'+id+'/roles/','PUT',{role_ids}),
  resetPassword:(id:number,password:string)=>json<void>('users/'+id+'/password/','POST',{password}),
  status:(id:number,action:'lock'|'unlock'|'activate'|'deactivate')=>json<AdminUser>('users/'+id+'/'+action+'/','POST'),
  createRole:(input:{code:string;name:string;permission_ids:number[]})=>json<AdminRole>('roles/','POST',input),
  updateRole:(id:number,input:{name:string;is_active?:boolean;permission_ids?:number[]})=>json<AdminRole>('roles/'+id+'/','PATCH',input),
  audit:(page:number,module:string,action:string)=>apiRequest<ApiPage<AuditRow>>('api/v1/admin/audit/events/?'+new URLSearchParams({page:String(page),page_size:'20',...(module?{module}:{}),...(action?{action}:{})})),
};
export async function allAdminRoles():Promise<AdminRole[]>{
  const result:AdminRole[]=[];
  for(let page=1;;page++){
    const response=await identityAdminApi.roles(page);
    result.push(...response.results);
    if(!response.next)return result;
  }
}
