# Operational metrics and alerting

## Scrape endpoint

The API exposes Prometheus text metrics at `/api/v1/metrics/`. The endpoint is disabled unless `OBSERVABILITY_METRICS_TOKEN` is configured with a high-entropy secret of at least 32 characters. Scrapers must send:

```http
Authorization: Bearer <OBSERVABILITY_METRICS_TOKEN>
```

The endpoint returns 404 when the token is not configured or does not match. Keep the token in the deployment secret store; never put it in source control, scrape URLs, logs, or dashboards. Restrict scraper network access independently at the reverse proxy/firewall.

## Metrics and privacy

- Process uptime.
- HTTP response counts with only bounded method and status labels.
- PostgreSQL availability, clinic provisioning state, and document-storage free/total bytes.
- No URL/path, query string, user, patient, clinic name, request body, or arbitrary label values are exported.

HTTP counters and uptime are process-local and reset on process restart. They are suitable for a single API process per scrape target; deployments with multiple workers must scrape each worker separately or replace the in-process registry with a shared metrics backend before relying on aggregate request rates.

The storage probe measures the filesystem containing `DOCUMENT_STORAGE_ROOT`; it does not inspect unrelated volumes.

## Alerts

Load `prometheus-alerts.yml` into the operator-managed Prometheus rule configuration. Rules cover sustained API 5xx responses, database unavailability, and low/unreadable document storage. Prometheus Alertmanager routing and notification destinations are deployment-owned and must be configured separately. Do not route test alerts to production recipients.

Backup-failure alerting is intentionally not configured in this change: the backup subsystem from DR-09-03 is not yet part of the main baseline. Add a backup outcome metric and rule when that subsystem is integrated.

## Security and operations

- Configure a random token with at least 32 characters through the deployment secret manager.
- Do not expose the metrics endpoint directly to the public internet.
- Use TLS between the scraper and API where traffic leaves the host.
- Keep scrape access restricted to the monitoring service.
- Existing JSON logging and request correlation remain unchanged; never log the metrics bearer token.
