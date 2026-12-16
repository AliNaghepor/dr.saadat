import test,{afterEach,mock} from 'node:test';
import assert from 'node:assert/strict';
import {cleanup,fireEvent,render,screen} from '@testing-library/react';

let ready=false;
const paths:string[]=[];
class FakeApiError extends Error {constructor(public code:string){super(code);}}
mock.module('../../api/client',{namedExports:{
  ApiError:FakeApiError,
  apiRequest:async(path:string)=>{
    paths.push(path);
    if(!ready)throw new FakeApiError('SERVICE_UNAVAILABLE');
    return {status:'ready',database:'ok',installation:'configured',clinic:'configured'};
  },
}});
mock.module('../layout/WindowFrame',{namedExports:{WindowFrame:()=>null}});
const {HostConnectionGate}=await import('./HostConnectionGate');
afterEach(()=>{cleanup();ready=false;paths.length=0;});

test('workspace remains unavailable until database and installation are ready',async()=>{
  render(<HostConnectionGate><button>ثبت اطلاعات</button></HostConnectionGate>);
  await screen.findByText('سرویس یا پایگاه داده میزبان هنوز آماده نیست.');
  assert.ok(screen.getByRole('heading', {name:'اتصال به سامانه مطب برقرار نیست'}));
  assert.equal(screen.queryByRole('button',{name:'ثبت اطلاعات'}),null);
  ready=true;
  fireEvent.click(screen.getByRole('button',{name:'بررسی دوباره اتصال'}));
  await screen.findByRole('button',{name:'ثبت اطلاعات'});
  assert.ok(paths.every(path=>path==='api/v1/health/ready/'));
});
test('transport interruption removes live workspace and requires a fresh authoritative load',async()=>{
  ready=true;
  render(<HostConnectionGate><button>ثبت پرداخت</button></HostConnectionGate>);
  await screen.findByRole('button',{name:'ثبت پرداخت'});
  ready=false;
  fireEvent(window,new window.CustomEvent('clinic:host-unavailable',{detail:'API_TLS_INVALID'}));
  await screen.findByText('گواهی امن HTTPS میزبان معتبر نیست. با مسئول شبکه تماس بگیرید.');
  assert.equal(screen.queryByRole('button',{name:'ثبت پرداخت'}),null);
  assert.ok(screen.getByText(/نتیجه درخواست قبلی ممکن است نامشخص باشد/));
  ready=true;
  fireEvent.click(screen.getByRole('button',{name:'بررسی دوباره اتصال'}));
  await screen.findByRole('button',{name:'بازگشت و دریافت اطلاعات به‌روز'});
  assert.ok(screen.getByRole('heading', {name:'ارتباط با میزبان برقرار شد'}));
  assert.ok(screen.getByText('قبل از ثبت دوباره، سوابق را بررسی کنید.', {exact:false}));
  assert.equal(screen.queryByRole('button',{name:'ثبت پرداخت'}),null);
  assert.ok(paths.every(path=>path==='api/v1/health/ready/'));
});
