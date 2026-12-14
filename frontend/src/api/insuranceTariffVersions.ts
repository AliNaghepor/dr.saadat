import { apiRequest } from './client';

export type InsuranceTariffVersionStatusResult = {
  version: { id: string; insurer_id: string; version_number: number; is_active: boolean };
  affected_count: number;
  tracking_code: string | null;
};

export function changeInsuranceTariffVersionStatus(
  insurerId: string,
  versionId: string,
  isActive: boolean,
  expectedAffectedCount: number,
) {
  return apiRequest<InsuranceTariffVersionStatusResult>(
    'api/v1/insurance/insurers/'+encodeURIComponent(insurerId)
      +'/tariff-versions/'+encodeURIComponent(versionId)+'/status/',
    {method:'POST',body:JSON.stringify({is_active:isActive,expected_affected_count:expectedAffectedCount})},
  );
}
