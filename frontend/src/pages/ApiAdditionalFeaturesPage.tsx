import { useClinic } from '../context/ClinicContext';
import { ApiInventoryPage } from './ApiInventoryPage';
import { additionalClinicFeatures } from '../utils/additionalClinicFeatures';

export function ApiAdditionalFeaturesPage() {
  const { currentUser } = useClinic();
  if (!additionalClinicFeatures(currentUser?.apiPermissionCodes ?? []).includes('warehouses')) return null;
  return <section className="space-y-4" dir="rtl">
    <ApiInventoryPage advancedOnly/>
  </section>;
}