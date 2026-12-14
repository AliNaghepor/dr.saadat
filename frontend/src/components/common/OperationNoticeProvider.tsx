import { useId, useState, type ReactNode } from 'react';
import { CheckCircle2, X } from 'lucide-react';
import { OperationNoticeContext, type OperationNotice } from '../../context/operationNotice';
import { toPersianDigits } from '../../utils/jalali';
import './operation-notice.css';

export function OperationNoticeProvider({children}:{children:ReactNode}) {
  const [notice,setNotice] = useState<OperationNotice | null>(null);
  const title=useId();
  return <OperationNoticeContext.Provider value={setNotice}>
    {children}
    {notice&&<dialog className="operation-notice" dir="rtl" aria-labelledby={title}
      ref={node=>{if(node&&!node.open&&typeof node.showModal==='function')node.showModal()}}
      onCancel={event=>{event.preventDefault();setNotice(null);}} onClose={()=>setNotice(null)}>
      <button className="operation-notice-close" type="button" aria-label="بستن اعلان عملیات" onClick={()=>setNotice(null)}><X size={20} aria-hidden="true"/></button>
      <CheckCircle2 className="operation-notice-icon" size={40} aria-hidden="true"/>
      <h2 id={title}>{notice.title}</h2>
      <p>{notice.referenceLabel}: <bdi dir="ltr">
        {typeof notice.reference==='number'?toPersianDigits(notice.reference):notice.reference}
      </bdi></p>
      <button className="operation-notice-confirm" type="button" onClick={()=>setNotice(null)}>باشه</button>
    </dialog>}
  </OperationNoticeContext.Provider>;
}
