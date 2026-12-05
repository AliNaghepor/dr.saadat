# Offline licensing payload contract (v1)

All timestamps are UTC ISO-8601 strings ending in `Z`. The host API returns the activation request; the vendor fills the signed payload using the exact field names below. JSON is signed as UTF-8 with sorted keys and compact separators. Do not add fields without incrementing the payload version.

## Activation request returned by the host

```json
{
  "version": 1,
  "product": "dr-saadat-backend",
  "installation_id": "UUID_FROM_HOST",
  "device_fingerprint": "64_LOWERCASE_HEX_CHARACTERS",
  "request_id": "64_LOWERCASE_HEX_CHARACTERS"
}
```

## License payload

All keys are required. Use `null` for `expires_at`, `previous_device_fingerprint`, and `support_challenge_id` when they do not apply.

```json
{
  "version": 1,
  "product": "dr-saadat-backend",
  "license_id": "VENDOR_ASSIGNED_UUID",
  "installation_id": "UUID_FROM_HOST",
  "device_fingerprint": "64_LOWERCASE_HEX_CHARACTERS",
  "revision": 1,
  "issued_at": "2026-12-05T10:00:00Z",
  "not_before": "2026-12-05T10:00:00Z",
  "expires_at": null,
  "customer_name": "Clinic label",
  "features": ["appointments", "finance"],
  "previous_device_fingerprint": null,
  "support_challenge_id": null
}
```

For renewal, keep the license ID and increase `revision`. For a device transfer, increase the revision, set `previous_device_fingerprint` to the prior binding, and set `support_challenge_id` to the verified transfer challenge. The token must still be signed with the license key.

## Control payload

All keys are required. `license_revision` binds the control to the currently installed license revision; `revision` is strictly increasing within that license revision. `expires_at=null` allows an offline control document to be imported after a long disconnected period; a non-null timestamp is the last time the host may apply it.

```json
{
  "version": 1,
  "product": "dr-saadat-backend",
  "license_id": "EXISTING_LICENSE_UUID",
  "installation_id": "UUID_FROM_HOST",
  "device_fingerprint": "64_LOWERCASE_HEX_CHARACTERS",
  "license_revision": 1,
  "revision": 1,
  "action": "suspend",
  "issued_at": "2026-12-05T10:00:00Z",
  "expires_at": null,
  "reason": "Vendor support case reference"
}
```

Supported actions: `suspend`, `resume` (only from suspended), and `revoke` (terminal for that license ID). Control documents use the license-signing key pair.

## Support response payload

The host creates the challenge at `POST /api/v1/license/support/challenges/`. The vendor response must copy the challenge's identifiers, fingerprints, nonce, and expiry exactly. It is signed with the separate support key pair.

```json
{
  "version": 1,
  "product": "dr-saadat-backend",
  "challenge_id": "CHALLENGE_UUID_FROM_HOST",
  "installation_id": "UUID_FROM_HOST",
  "license_id": "EXISTING_LICENSE_UUID",
  "source_device_fingerprint": "OLD_64_HEX_FINGERPRINT",
  "target_device_fingerprint": "NEW_64_HEX_FINGERPRINT",
  "nonce": "NONCE_FROM_HOST",
  "action": "transfer",
  "issued_at": "2026-12-05T10:05:00Z",
  "expires_at": "CHALLENGE_EXPIRY_FROM_HOST"
}
```

The response can be verified once. A later license payload must reference the same challenge, source fingerprint, target fingerprint, installation, and license ID. A successful transfer must also be followed by a separate signed revoke control on the old host.

## Signing and trust configuration

Use `tools/vendor_license_signer.py` with `--kind license`, `--kind control`, or `--kind support`. The private key file must be outside this repository; the signer refuses a path inside the repository. Use distinct Ed25519 key pairs for license/control and support.

To populate a host public-key map, export the raw 32-byte public key from the external PEM private key and Base64-encode it:

```python
import base64
from pathlib import Path
from cryptography.hazmat.primitives import serialization

private_key = serialization.load_pem_private_key(
    Path(r"E:\\VendorKeys\\license-ed25519.pem").read_bytes(),
    password=None,  # supply a secure passphrase for an encrypted PEM
)
raw_public_key = private_key.public_key().public_bytes(
    encoding=serialization.Encoding.Raw,
    format=serialization.PublicFormat.Raw,
)
print(base64.b64encode(raw_public_key).decode("ascii"))
```

Configure `LICENSE_PUBLIC_KEYS` and `SUPPORT_PUBLIC_KEYS` as JSON objects mapping key IDs to those Base64 public keys. Never configure a private key on the clinic host. During key rotation, keep old public keys trusted until all licenses and control documents signed by them have been replaced or retired.
