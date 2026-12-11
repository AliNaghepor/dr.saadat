# Private LAN HTTPS — isolated lab acceptance

The installed standalone Host continues to use its original loopback API and PostgreSQL. This opt-in maintenance workflow is **not production LAN acceptance**. Use synthetic data on an isolated private network. Device enrollment and revocation, per-device identity, operational CA issuance and renewal, and actual two-computer validation remain required.

## Approved prerequisites

- A Windows 11 x64 Host with working local services and an approved private network profile. Keep PostgreSQL and the Django listener on loopback.
- A stable managed DNS name resolving to the Host's current private IPv4 address. Configure the router/local DNS or DHCP reservation independently; the software does not broadcast discovery or edit router configuration.
- An independently approved Caddy Windows x64 executable and its known SHA-256. It is not downloaded by the installer and is not included in the existing offline bundle.
- An approved TLS server certificate matching that DNS name, its private key, and exactly one public CA PEM for Client trust. Keep all private key material on the Host; never include it in the installer or send it to Clients. Verify validity and trust chain independently.
- An approved explicit RFC1918 subnet and active Windows Private firewall with default inbound Block. Verify no pre-existing broad allow rule exposes TCP 443 or other clinic ports; no router forwarding.

## Host / Client

The packaged scripts in the installer resource directory provide:
- Enable-ClinicLan.ps1: takes HostName, PrivateSubnet, CaddyExecutable, CaddySha256, CertificatePem, PrivateKeyPem, TrustCaPem and explicit ConfirmLabLan. Validates inputs and the Caddy configuration, registers the dedicated gateway service, checks HTTPS with hostname/CA verification and the live upstream runtime identity, and opens only the scoped Private TCP 443 rule. Remote setup initialization and license activation are refused.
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
