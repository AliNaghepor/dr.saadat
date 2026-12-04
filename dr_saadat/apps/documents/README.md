# Documents module

The documents module stores private patient-owned attachments. It is intentionally separate from the printable document templates in the frontend.

## Ownership and sources

Every document has one authoritative Patient owner. An optional source reference may identify a treatment session, appointment or insurance referral, but the referenced row must belong to that same patient. Source references are UUIDs rather than cross-module foreign keys, matching the existing bounded-context boundary.

## API

- GET/POST /api/v1/patients/{patient_id}/documents/
- GET /api/v1/patients/{patient_id}/documents/{document_id}/download/

Upload requires patients.read and documents.create. Listing requires patients.read and documents.read. Downloading requires patients.read and documents.download. Treatment-session, appointment and insurance-referral documents additionally require treatments.read, appointments.read or insurance.referrals.read, respectively. A user without source permission cannot discover or download those documents.

There is no public media URL and no delete endpoint. Downloads are authorized on every request and are always sent as attachments with nosniff.

## File policy

Only PDF, JPEG, PNG and WEBP are accepted. Extension and file signature must agree. Empty files, unsupported types and files above DOCUMENT_MAX_UPLOAD_BYTES are rejected. The original filename is normalized and stored as metadata; the physical storage key is a random UUID and never contains the user-supplied filename. SHA-256 is calculated while validating the stream.

DOCUMENT_STORAGE_ROOT must be an absolute path outside BASE_DIR. The default is a sibling data directory (../dr-saadat-data/documents), not a directory served by Django or the frontend. The application stores only the opaque storage key in PostgreSQL.

## Antivirus

When DOCUMENT_ANTIVIRUS_REQUIRED=true, uploads are streamed to ClamAV using its INSTREAM protocol. A scanner outage fails closed with HTTP 503; an infected file is rejected. In production the setting defaults to required when DJANGO_DEBUG=false. Development can explicitly disable it; in that mode the document is marked not_scanned, not clean. Configure CLAMD_HOST, CLAMD_PORT and CLAMD_TIMEOUT_SECONDS for the daemon.

No upload is considered antivirus-clean when scanning is disabled. Deployment readiness therefore requires ClamAV to be installed and reachable in production.

## Permissions

The migration seeds documents.read, documents.download and documents.create. It does not silently grant them to any role. Assign the required codes to clinic roles through the existing role-management workflow.
