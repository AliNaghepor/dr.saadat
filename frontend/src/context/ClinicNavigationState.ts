import { createContext, useContext } from 'react';

export interface ClinicNavigationState {
  activeModule: string;
  setActiveModule: (module: string, panel?: string) => void;
  activePanel?: string;
}

export const ClinicNavigationContext = createContext<ClinicNavigationState | undefined>(undefined);

export const useClinicNavigationOptional = () => useContext(ClinicNavigationContext);

export const useClinicNavigation = () => {
  const context = useClinicNavigationOptional();
  if (!context) {
    throw new Error('useClinicNavigation must be used within a ClinicNavigationProvider');
  }
  return context;
};
