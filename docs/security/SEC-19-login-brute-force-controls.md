# Login brute-force protection

The login endpoint maintains two hashed counters: an account-and-source-IP bucket and a source-IP bucket. Bucket identifiers are HMAC-SHA-256 digests keyed by Django's secret; raw usernames and source IPs are not stored in the throttle table.

The policy is deployment-configurable:
- `LOGIN_THROTTLE_WINDOW_SECONDS` (default 900)
- `LOGIN_THROTTLE_LOCKOUT_SECONDS` (default 900)
- `LOGIN_THROTTLE_ACCOUNT_IP_MAX_ATTEMPTS` (default 5)
- `LOGIN_THROTTLE_IP_MAX_ATTEMPTS` (default 20)

All values must be positive integers and are validated at startup. A blocked login returns HTTP 429 with Retry-After through DRF's Throttled exception. The same generic invalid-credentials response is retained for unknown users and wrong passwords.

Scope limitation: this change configures the existing login protection only. The repository currently has no OTP endpoint in this flow, and search/upload throttling is not claimed as implemented here. Those surfaces require their own scoped limits and tests. The task also depends on DR-02-04 session lifecycle policy; do not treat this PR as final acceptance of the complete security task.

Local validation:
```powershell
./scripts/test-backend.ps1 -PytestArgs @('tests/test_login_throttle.py', 'tests/test_identity_authentication.py', '-q')
./scripts/verify.ps1
./scripts/test-backend.ps1
```
No local tests or CI were run during implementation.
