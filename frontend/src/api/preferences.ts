import {apiRequest} from './client';

const profile = 'api/v1/auth/preferences/';
const dental = 'api/v1/treatments/preferences/dental-notation/';
type Theme = {theme:string};
export type Notation = 'fdi'|'palmer';
type Dental = {notation:Notation};
export const preferencesApi = {
  get: () => apiRequest<Theme>(profile),
  theme: (theme:string) => apiRequest<Theme>(profile,{method:'PATCH',body:JSON.stringify({theme})}),
  dental: () => apiRequest<Dental>(dental),
  notation: (notation:Notation) => apiRequest<Dental>(dental,{method:'PUT',body:JSON.stringify({notation})}),
};
