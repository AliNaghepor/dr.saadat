/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import React, { createContext, useContext, useState } from 'react';

export interface ClinicNavigationState {
  activeModule: string;
  setActiveModule: (module: string) => void;
}

const ClinicNavigationContext = createContext<ClinicNavigationState | undefined>(undefined);

export const ClinicNavigationProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [activeModule, setActiveModule] = useState('dashboard');

  return (
    <ClinicNavigationContext.Provider value={{ activeModule, setActiveModule }}>
      {children}
    </ClinicNavigationContext.Provider>
  );
};

export const useClinicNavigationOptional = () => useContext(ClinicNavigationContext);

export const useClinicNavigation = () => {
  const context = useClinicNavigationOptional();
  if (!context) {
    throw new Error('useClinicNavigation must be used within a ClinicNavigationProvider');
  }
  return context;
};
