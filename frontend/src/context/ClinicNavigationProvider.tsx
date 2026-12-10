/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import React, { useState } from 'react';

import { ClinicNavigationContext } from './ClinicNavigationState';

export const ClinicNavigationProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [activeModule, setActiveModule] = useState('dashboard');

  return (
    <ClinicNavigationContext.Provider value={{ activeModule, setActiveModule }}>
      {children}
    </ClinicNavigationContext.Provider>
  );
};
