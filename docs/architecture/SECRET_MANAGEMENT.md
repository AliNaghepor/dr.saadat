# Secret management policy

## Scope and trust boundary

Application secrets are supplied by the process environment. Django does not read `.env` files, and no secret is generated at application startup. The operator or deployment layer is responsible for generating, provisioning, protecting, and rotating secret values before starting the process.

Never commit real secrets, place them in source code, expose them in command-line arguments, include them in logs or error messages, or copy production values into tests, fixtures, screenshots, or documentation. `.env.example` contains an intentionally invalid placeholder, not a usable key.

## Django signing key

- `DJANGO_SECRET_KEY` is mandatory and has no default.
- The value must contain at least 50 printable ASCII characters, must not contain whitespace or commas, must not be a known placeholder, and must have sufficient character diversity to reject trivial repeated-character values.
- Generate a new key using Python's cryptographically secure `secrets` module; do not invent one manually or reuse a key between installations.
- Store it in the deployment secret store or protected service configuration and inject it into the process environment. Restrict read access to the service identity and administrators who operate the installation.
- Do not print the value after provisioning. Do not pass it as a command-line argument, because process listings and shell history may expose arguments.
- Each clinic installation and each independent environment must have a distinct key. CI creates a fresh throwaway key for each run.

### Generate a key locally

PowerShell (the value is assigned to the current process environment and is not written to a file):

```powershell
$env:DJANGO_SECRET_KEY = (python -c "import secrets; print(secrets.token_urlsafe(64))").Trim()
```

For a service deployment, generate the key in a trusted provisioning step and place it directly into the protected environment/secret mechanism used by the service manager. Do not persist it in the repository or a shared plaintext `.env` file.

## Backup encryption key

- `BACKUP_ENCRYPTION_KEY` is a separate 32-byte random key encoded as URL-safe Base64. It is not derived from `DJANGO_SECRET_KEY` and must not be reused for Django signing, database credentials, or any other purpose.
- The backup service uses HKDF-SHA-256 with a fresh per-archive salt to derive an AES-256-GCM key. The archive's authentication tag protects the complete encrypted payload.
- The key is not stored in PostgreSQL, the application repository, or the backup archive. Keep it in the Host's protected secret mechanism and in an independently protected offline key escrow so a disk failure does not destroy the only decryption key.
- A backup archive is not portable without its matching encryption key. Transfer the archive and key through separate protected channels. Do not write the key into the archive, manifest, support bundle, logs, or operator ticket.
- The current backup format does not embed a key ID or implement multi-key decryption. Do not replace/rotate the active backup key while retained archives still depend on it. A planned change requires preserving the exact old key securely and proving old archive verification; a compromised key requires a separately approved re-encryption/retention response.

## Planned key rotation

Django supports verification with previous keys through `SECRET_KEY_FALLBACKS`. The application maps the optional `DJANGO_SECRET_KEY_FALLBACKS` environment variable to that setting. It accepts a comma-separated list of unique previous keys; each key is subject to the same validation as the current key. The current key cannot also appear in the fallback list.

For a routine rotation:

1. Generate a new independent key.
2. Set the new value as `DJANGO_SECRET_KEY` and the immediately previous key as the sole `DJANGO_SECRET_KEY_FALLBACKS` entry.
3. Deploy the same configuration to all application processes and restart them so new signatures use the new key while eligible old signatures can still be verified.
4. Keep the old key only for the documented lifetime of signed data that must remain valid, then remove it from the fallback list and restart the processes.
5. Securely retire the old key according to the installation's secret-retention policy.

Fallback keys remain sensitive secrets. Keep the list as short as possible and never use a fallback to preserve trust in a key known or suspected to be compromised. For a suspected compromise, remove the compromised key from all active/fallback configuration, rotate immediately, and accept invalidation of data signed with that key. Review affected sessions, tokens, password-reset links, and other signed artifacts according to the feature-specific policy.

## Incident handling and operational controls

- Treat accidental disclosure through Git, logs, support bundles, backups, shell history, or screenshots as a compromise.
- Revoke/rotate the affected key; deleting the exposed value from the latest commit alone does not undo disclosure from Git history or clones.
- Limit secret access to the minimum service/operator identities; avoid copying secrets between development, CI, staging, and production.
- Backups and deployment exports that contain injected secrets require the same protection as the live secret store. The encrypted backup archive intentionally excludes the backup-encryption key; the key must be held separately.
- Do not log environment dictionaries, Django settings, database URLs, or secret values during diagnostics.
- The current implementation validates values at startup but does not provide a secret manager, encrypted-at-rest store, or automatic rotation scheduler. Those are deployment/installation responsibilities and must be designed for the Windows offline/LAN release topology before production rollout.

## Verification

Automated tests cover missing, short, placeholder, low-diversity, malformed fallback, duplicate fallback, and current-key reuse cases. CI generates a unique ephemeral signing key for each run and does not keep a fixed Django signing key in the workflow source.
