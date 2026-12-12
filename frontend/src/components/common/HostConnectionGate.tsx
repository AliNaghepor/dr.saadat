import { useEffect, useRef, useState, type ReactNode } from 'react';
import { ApiError, apiRequest } from '../../api/client';
import { ConnectionStatusScreen } from './ConnectionStatusScreen';

const messages: Record<string,string> = {
  API_NOT_CONFIGURED: 'آدرس میزبان مطب هنوز تنظیم نشده است.',
  API_CONFIGURATION_INVALID: 'تنظیمات ارتباط با میزبان معتبر نیست.',
  API_RESTART_REQUIRED: 'آدرس میزبان تغییر کرده است. برنامه را ببندید و دوباره باز کنید.',
  API_TLS_INVALID: 'گواهی امن HTTPS میزبان معتبر نیست. با مسئول شبکه تماس بگیرید.',
  API_REDIRECT_REFUSED: 'تغییر مقصد سرویس مطب پذیرفته نشد.',
  SERVICE_UNAVAILABLE: 'سرویس یا پایگاه داده میزبان هنوز آماده نیست.',
  NETWORK_UNAVAILABLE: 'ارتباط با میزبان برقرار نشد. شبکه و روشن بودن لپ‌تاپ اصلی را بررسی کنید.',
  API_UNAVAILABLE: 'سرویس میزبان در دسترس نیست.',
};
type Ready = {status:string;database:string;installation:string;clinic:string};

export function HostConnectionGate({children}:{children:ReactNode}) {
  const [ready,setReady]=useState(false);
  const [reason,setReason]=useState('');
  const [checking,setChecking]=useState(true);
  const [interrupted,setInterrupted]=useState(false);
  const [recovered,setRecovered]=useState(false);
  const retry=useRef<()=>void>(()=>{});
  useEffect(()=>{
    let active=true;
    let pending=false;
    let generation=0;
    let controller:AbortController|undefined;
    let connected=false;
    let lost=false;
    function failure(code:string) {
      if (!active) return;
      if (connected) { lost=true;setInterrupted(true); }
      connected=false;
      setReady(false);
      setRecovered(false);
      setReason(code);
    }
    async function probe() {
      if (!active||pending) return;
      pending=true;
      const version=++generation;
      const requestController=new AbortController();
      controller=requestController;
      const timeout=window.setTimeout(()=>requestController.abort(),5000);
      setChecking(true);
      try {
        const status=await apiRequest<Ready>('api/v1/health/ready/',{
          signal:requestController.signal,cache:'no-store',
        });
        if(!active||version!==generation)return;
        if(!status||status.status!=='ready'||status.database!=='ok'||status.installation!=='configured'||status.clinic!=='configured'){
          failure('SERVICE_UNAVAILABLE');return;
        }
        connected=true;
        setReason('');
        if(lost){setRecovered(true);}
        else setReady(true);
      }catch(cause){
        if(active&&version===generation)failure(cause instanceof ApiError?cause.code:'NETWORK_UNAVAILABLE');
      }finally{
        window.clearTimeout(timeout);
        pending=false;
        if(active)setChecking(false);
      }
    }
    function onUnavailable(event:Event){
      // A failure in a business request supersedes a concurrent older probe.
      // No automatic replay of any business command takes place.
      generation++;
      controller?.abort();
      failure(typeof (event as CustomEvent).detail==='string'?(event as CustomEvent).detail:'NETWORK_UNAVAILABLE');
    }
    function onOffline(){onUnavailable(new Event('offline'));}
    retry.current=()=>{void probe();};
    void probe();
    const timer=window.setInterval(probe,15000);
    window.addEventListener('focus',retry.current);
    window.addEventListener('online',retry.current);
    window.addEventListener('offline',onOffline);
    window.addEventListener('clinic:host-unavailable',onUnavailable);
    const retryListener=retry.current;
    return()=>{
      active=false;generation++;controller?.abort();
      window.clearInterval(timer);
      window.removeEventListener('focus',retryListener);
      window.removeEventListener('online',retryListener);
      window.removeEventListener('offline',onOffline);
      window.removeEventListener('clinic:host-unavailable',onUnavailable);
      retry.current=()=>{};
    };
  },[]);
  if(ready)return <>{children}</>;
  const title = recovered ? 'ارتباط با میزبان برقرار شد' :
    reason && !checking ? 'اتصال به سامانه مطب برقرار نیست' : 'در حال اتصال به دیتابیس مطب';
  const detail = recovered ? 'سرویس و دیتابیس پاسخ معتبر دادند.' :
    reason ? messages[reason] || 'وضعیت اتصال به میزبان نامشخص است.' :
    'در حال بررسی آمادگی سرویس و پایگاه داده…';

  return <ConnectionStatusScreen
    kind={recovered ? 'recovered' : reason ? 'unavailable' : 'checking'}
    title={title}
    detail={detail}
    warning={interrupted ? (recovered ? 'قبل از ثبت دوباره، سوابق را بررسی کنید. برنامه درخواست قبلی را خودکار تکرار نمی\u200cکند.' : 'اگر هنگام ثبت اطلاعات ارتباط قطع شد، پس از ورود مجدد ابتدا سوابق را بررسی کنید. نتیجه درخواست قبلی ممکن است نامشخص باشد؛ برنامه آن را خودکار تکرار نمی\u200cکند.') : undefined}
    note={recovered ? 'برای نمایش اطلاعات به‌روز، برنامه دوباره بارگیری می‌شود.' : 'تا تأیید اتصال هیچ فرم عملیاتی فعال نیست. اطلاعات پرونده روی این دستگاه به صورت آفلاین ذخیره نمی‌شود. در شبکه محلی، اینترنت لازم نیست.'}
    actionLabel={recovered ? 'بازگشت و دریافت اطلاعات به‌روز' : checking ? 'در حال بررسی…' : 'بررسی دوباره اتصال'}
    busy={!recovered && checking}
    onAction={recovered ? () => window.location.reload() : () => retry.current()}
  />;
}
