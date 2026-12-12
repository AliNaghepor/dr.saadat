import type { ReactNode } from 'react';
export type DashboardPeriod = {id:string; caption:string; labels:string[]; patient:number[]; insurance:number[]; hasInsurance:boolean};
export type DashboardCard = {name:string; group:string; icon:number; route:[number,number]; metrics:{label:string;value:number}[]; snapshot?:[string,number]};
export type DashboardReport = {doctors:{name:string; count:number; patients:number}[]|null; treatments:{name:string; count:number; other?:boolean}[]|null; count:number; cards:DashboardCard[]};
export default function DashboardLayout(props:{
  go:(route:number, tab?:number)=>void; period:DashboardPeriod; patient:number|null; insurance:number|null;
  report:DashboardReport|null; snapshots:Record<string,number>; controls:ReactNode; status?:string; error?:boolean; demo?:boolean;
}): ReactNode;
