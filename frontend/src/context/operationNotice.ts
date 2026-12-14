import { createContext, useContext } from 'react';

export type OperationNotice = {
  title: string;
  referenceLabel: string;
  reference: string | number;
};

export const OperationNoticeContext = createContext<(notice: OperationNotice) => void>(()=>{});
export const useOperationNotice = () => useContext(OperationNoticeContext);
