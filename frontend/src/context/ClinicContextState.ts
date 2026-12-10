import { createContext, useContext } from 'react';
import type { ClinicContextType } from './ClinicProvider';

export const ClinicContext = createContext<ClinicContextType | undefined>(undefined);

// Optional context access is required by shell UI shown before ClinicProvider (e.g. license activation).
export const useClinicOptional = () => useContext(ClinicContext);

export const useClinic = () => {
  const context = useContext(ClinicContext);
  if (!context) {
    throw new Error('useClinic must be used within a ClinicProvider');
  }
  return context;
};
