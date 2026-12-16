/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import React, { useState } from 'react';

import { ClinicNavigationContext } from './ClinicNavigationState';

export const ClinicNavigationProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [target, setTarget] = useState<{ module: string; panel?: string }>({ module: 'dashboard' });
  const setActiveModule = (module: string, panel?: string) => setTarget({ module, panel });

  return (
    <ClinicNavigationContext.Provider value={{ activeModule: target.module, activePanel: target.panel, setActiveModule }}>
      {children}
    </ClinicNavigationContext.Provider>
  );
};
