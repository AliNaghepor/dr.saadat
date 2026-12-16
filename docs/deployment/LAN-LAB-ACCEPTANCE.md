# Private LAN HTTPS — isolated lab acceptance

The installed standalone Host continues to use its original loopback API and PostgreSQL. This opt-in maintenance workflow is **not production LAN acceptance**. Use synthetic data on an isolated private network. Device certificate enrollment and revocation are implemented as administrator maintenance operations; operational CA issuance, renewal, hardware-backed keys, and actual two-computer validation remain required.

## Approved prerequisites

- A Windows 11 x64 Host with working local services and an approved private network profile. Keep PostgreSQL and the Django listener on loopback.
- A stable managed DNS name resolving to the Host's current private IPv4 address. Configure the router/local DNS or DHCP reservation independently; the software does not broadcast discovery or edit router configuration.
- An independently approved Caddy Windows x64 executable and its known SHA-256. It is not downloaded by the installer and is not included in the existing offline bundle.
- An approved TLS server certificate matching that DNS name, its private key, and exactly one public CA PEM for Client trust. Keep all private key material on the Host; never include it in the installer or send it to Clients. Verify validity and trust chain independently.
- An approved explicit RFC1918 subnet and active Windows Private firewall with default inbound Block. Verify no pre-existing broad allow rule exposes TCP 443 or other clinic ports; no router forwarding.

## Host / Client

The packaged scripts in the installer resource directory provide:
- Enable-ClinicLan.ps1: takes HostName, PrivateSubnet, CaddyExecutable, CaddySha256, CertificatePem, PrivateKeyPem, TrustCaPem, ClientCaPem, ProbeClientCertificatePem, ProbeClientPrivateKeyPem and explicit ConfirmLabLan. Validates inputs and the Caddy configuration, registers the dedicated gateway service, checks HTTPS with hostname/CA verification and the live upstream runtime identity, and opens only the scoped Private TCP 443 rule. Remote setup initialization and license activation are refused.
- Set-ClinicClientTrust.ps1: after normal Client installation with the same HTTPS origin, accepts CaPem, ExpectedSha256 and HostOrigin. Confirm the CA file fingerprint via an independent approved channel. The app trust file is pinned by hash and restricted by ACL. The Windows system trust store is not modified. Close and reopen the desktop application after updating trust.
- Disable-ClinicLan.ps1: removes the named gateway firewall rule, stops and unregisters the owned gateway service and renames the restricted gateway directory. The local API, database and patient data are unchanged. Retired configurations contain sensitive TLS key material and must be handled under the clinic's protected maintenance policy. Host repair/upgrade/uninstall refuses to proceed while the gateway remains configured; disable it first, then re-enable using approved inputs after successful local readiness.

No insecure certificate fallback, public listening database, or automatic forwarding to an arbitrary newly configured origin is permitted. DNS changes may reconnect to the same TLS hostname; a changed hostname or CA pin requires a fresh desktop process.

## Required acceptance

1. Run syntax checks and the desktop security suite; validate the actual Caddyfile with the approved version of Caddy.
2. On two separate Windows machines, verify installation, TLS chain and hostname, public CA hash, login, authorized read/write, and logout. Confirm Secure session cookie behavior in the Electron loopback proxy.
3. Reject an incorrect CA, hostname, certificate expiry, outside-subnet connection and unsafe cross-origin request; confirm Django CSRF is still enforced. Confirm Client cannot initialize the clinic or activate a license remotely.
4. Verify PostgreSQL and the upstream API are not reachable from Client. Inspect all effective firewall rules.
5. Interrupt Wi-Fi, restart Host, change its private IP and update DNS. Verify no writes are reported successful without server acknowledgement, no automatic financial replay, and fresh server state after reconnection.
6. Disable, repair and re-enable the gateway; verify the live runtime identity again. Test certificate replacement and expiry handling.

Do not deploy the lab gateway with real patient data until the remaining production controls have been implemented and accepted. Passing syntax and unit tests does not establish actual Windows LAN operation.


## Mutual TLS device registry

The gateway requires both a valid client certificate issued by the separately approved client CA and a matching individual leaf certificate in the protected allowlist. It must reject the connection without a device certificate before forwarding HTTP. Application login and all Django permissions remain independent requirements.

- Initial Host provisioning needs a separately issued, current client-authentication probe certificate and key. Provisioning checks a positive and negative TLS readiness probe before opening the firewall. The probe certificate is initially enrolled; revoke it after a real Client has been verified if it is only a maintenance credential.
- Set-ClinicLanDevice.ps1 (elevated Host) supports List, Enroll and Revoke. Enrollment requires the public PEM certificate and independently confirmed SHA-256 of its DER encoding (not a hash of the PEM file). Revocation moves that exact certificate to the protected persistent revoked registry and restarts the gateway; if validation fails or no allowed certificate remains, the gateway stays stopped. The local Host remains operational. Existing TLS connections are terminated during gateway maintenance; a previously committed transaction is not undone.
- Set-ClinicClientDevice.ps1 runs as the actual Windows user of the Client, not a different elevated account. Supply the individually issued public leaf PEM, its matching private PEM, approved DER SHA-256 and configured HTTPS origin. It protects the copied key using Windows current-user DPAPI plus restricted filesystem ACLs. The app decrypts the credential only in the main process, checks certificate/key correspondence, validity and fingerprint, and requires a fresh process after changing credentials. The renderer never receives the key.
- Preserve the authoritative Host device registry under persistent data storage during maintenance. Retired gateway configurations do not reset revocation history. A revoked certificate must not be re-enrolled. A new approved certificate is required for replacement.
- Credential issuance is external to this workflow. The credential is a certificate identity, not proof of an uncopyable hardware identity. Original key issuance inputs must be secured separately. A user who controls the Windows account or a privileged administrator may be able to access that account's key; DPAPI does not protect against a compromised running account. TPM-backed issuance and device-specific audit/session binding have not been implemented.
- Validate a second certificate from the same CA which is not enrolled, enrolled valid certificate, wrong private key, revoked certificate after gateway restart, and a changed or expired certificate. Test both initial enrollment and re-enrollment refusal after Host repair, and verify that the local Host does not require the remote device credential. These are acceptance requirements, not completed tests.
