# MPSTATS API integration

## Credentials
Set `MPSTATS_API_TOKEN` in the runtime environment or GitHub Actions secret store. Never commit `.env`, paste the token into chat, or print request headers. The MPSTATS API uses `X-Mpstats-TOKEN`.

## Verified connectivity
The protected GitHub Actions manual check completed successfully:
- Authentication status: `connected`.
- The quota endpoint returned account quota fields for WB and Ozon.
- The check calls only `GET /api/user/report_api_limit`.
- It does not call SKU report endpoints, collect product analytics, or send the token to logs.

This verifies authentication and quota visibility only. It does not yet verify access to a particular SKU report or the response schema for product analytics.

## Tracked SKU catalog
The current source of truth is `config/tracked_products.yaml`. It contains five products and ten exact marketplace SKU IDs:
- Крапива — WB and Ozon.
- Тройчатка — WB and Ozon.
- Кора осины молотая — WB and Ozon.
- Пижма — WB and Ozon.
- Чага берёзовая — WB and Ozon.

## SKU analytics
Use `MPStatsClient.sku_report(marketplace, sku, report, d1=..., d2=...)`.
- WB prefix: `/api/analytics/v1/wb/items/{sku}`
- Ozon prefix: `/api/analytics/v1/oz/items/{sku}`
- SKU report names are allow-listed in the client.
- Date parameters are ISO dates.
- Before a live report request, confirm the report name, parameters, plan access and quota cost. Start with one SKU per marketplace and inspect the response before scaling.

## Quota and reliability
API quota depends on subscription. A 429 response is handled using `Retry-After` when supplied. Retry count is intentionally low. Scheduled bulk jobs must inspect quota first and batch requests; do not run frequent scans until quota budget is measured.

## Data boundaries
MPSTATS external analytics estimates competitor and market metrics. Seller cabinet data connected to MPSTATS is a distinct source for own sales, orders and stock. Keep source type, marketplace, period and fetched timestamp on every persisted record.

## Verified API references
Endpoint paths, authentication header, quota endpoint, WB SKU report names and Ozon SKU report names are based on the MPSTATS-maintained public repository `mpstats-io/claude-code-skills`. The logged-in account API documentation remains authoritative for plan access and endpoint-specific payload requirements.
