import { createContext, useContext } from 'react';

export type LicenseStatus = {
  licensed: boolean;
  read_only?: boolean;
  reason: string;
  installation_id?: string;
  authorization_valid_until?: string;
  license_offline_valid_until?: string;
  revocation_valid_until?: string;
  days_remaining?: number;
};

export const LicenseStatusContext = createContext<(LicenseStatus & { requestRenewal: () => void }) | null>(null);

export function useApiLicenseStatus() {
  return useContext(LicenseStatusContext);
}

