# MPSTATS API integration

## Credentials
Set `MPSTATS_API_TOKEN` in the runtime environment or GitHub Actions secret store. Never commit `.env`, paste the token into chat, or print request headers. The MPSTATS API uses `X-Mpstats-TOKEN`.

## Verified connectivity
The protected GitHub Actions manual check completed successfully:
- Authentication status: `connected`.
- The quota endpoint returned account quota fields for WB and Ozon.
- The check calls only `GET /api/user/report_api_limit`.
- It does not call SKU report endpoints, collect product analytics, or send the token to logs.

This verifies authentication and quota visibility only. It does not verify access to a particular SKU report or the response schema for product analytics.

## Tracked SKU catalog
The current source of truth is `config/tracked_products.yaml`. It contains five products and ten exact marketplace SKU IDs:
- Крапива — WB and Ozon.
- Тройчатка — WB and Ozon.
- Кора осины молотая — WB and Ozon.
- Пижма — WB and Ozon.
- Чага берёзовая — WB and Ozon.

## SKU analytics and report contract
The report paths and parameters in `MPStatsClient.sku_report` follow the MPSTATS-maintained public scripts:
- WB full report: `GET /api/analytics/v1/wb/items/{sku}/full`, optional `d1` and `d2`.
- Ozon full report: `GET /api/analytics/v1/oz/items/{sku}/full`, no date parameters in the maintained wrapper.
- Ozon `by_day` and `balance` reports require a point `date` parameter; the client exposes it as `point_date`.
- Other reports have endpoint-specific date/FBS requirements. These are validated before the request.
- Report names are allow-listed; unknown names are rejected locally without an API call.

## Controlled live probe
The existing `.github/workflows/daily-scan.yml` workflow contains a manual `mode` selector:
- `connectivity` checks authentication and quota only.
- `probe_troychatka` runs unit/contract tests, checks current quota, then requests exactly one WB `full` report and one Ozon `full` report for **Тройчатка**.
- The probe requires at least three remaining quota units before making the two report requests (one reserved for the quota check).
- The response is uploaded as a short-lived artifact named `troychatka-mpstats-probe` for schema inspection.

The probe does not iterate over all five products and is not scheduled. It has not yet been executed; only connectivity/quota access has been verified. To expose the updated selector in the Actions UI, run the existing **Daily market scan** workflow using branch `feat/mpstats-ai-platform-foundation`.

## Quota and reliability
API quota depends on subscription. A 429 response is handled using `Retry-After` when supplied. Retry count is intentionally low. Scheduled bulk jobs must inspect quota first and batch requests; do not run frequent scans until quota budget is measured.

## Data boundaries
MPSTATS external analytics estimates competitor and market metrics. Seller cabinet data connected to MPSTATS is a distinct source for own sales, orders and stock. Keep source type, marketplace, period and fetched timestamp on every persisted record.

## Verified API references
Endpoint paths, authentication header, quota endpoint, WB SKU report names and Ozon SKU report names are based on the MPSTATS-maintained public repository `mpstats-io/claude-code-skills`, particularly its WB/Ozon SKU wrapper scripts and auth reference. The logged-in account API documentation remains authoritative for plan access and endpoint-specific payload requirements.
