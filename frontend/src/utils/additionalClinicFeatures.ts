export type AdditionalClinicFeature = 'laboratory' | 'warehouses';
export function additionalClinicFeatures(grants: readonly string[]): AdditionalClinicFeature[] {
  return [
    ...(grants.includes('patients.read') && (grants.includes('treatments.lab.read') || grants.includes('treatments.lab.create')) ? ['laboratory' as const] : []),
    ...(grants.includes('inventory.warehouse.view') || grants.includes('inventory.unit.view') ? ['warehouses' as const] : []),
  ];
}
