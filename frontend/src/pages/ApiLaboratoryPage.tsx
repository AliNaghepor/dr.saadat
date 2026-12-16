import { useClinic } from '../context/ClinicContext';
import { useApiLicenseStatus } from '../components/auth/ApiLicenseActivation';
import { canAccessClinicModule } from '../utils/authorization';
import LaboratoryWorkspace from './LaboratoryWorkspace';

export function ApiLaboratoryPage() {
  const { currentUser } = useClinic();
  const grants = currentUser?.apiPermissionCodes ?? [];
  const readOnly = useApiLicenseStatus()?.read_only === true;
  if (!canAccessClinicModule(currentUser, 'laboratory')) return <p role="alert">مجوز دسترسی به لابراتوار را ندارید.</p>;
  return <LaboratoryWorkspace notation={currentUser?.toothNumberDisplay ?? 'fdi'}
    canRead={grants.includes('treatments.lab.read')} readOnly={readOnly}
    canCreate={!readOnly&&grants.includes('treatments.lab.create')}
    canUpdate={!readOnly&&grants.includes('treatments.lab.update')}
    canCancel={!readOnly&&grants.includes('treatments.lab.cancel')}/>;
}
