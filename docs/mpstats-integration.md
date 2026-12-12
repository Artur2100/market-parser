# MPSTATS API integration

## Credentials
Set `MPSTATS_API_TOKEN` in the runtime environment or GitHub Actions secret store. Never commit `.env`, paste the token into chat, or print request headers. The MPSTATS API uses `X-Mpstats-TOKEN`.

## First connectivity check
Locally:
1. Create a local `.env` file (ignored by Git) or export `MPSTATS_API_TOKEN`.
2. Install dependencies: `pip install -r requirements.txt`.
3. Run: `python -m app.mpstats.cli`.

The CLI calls `GET /api/user/report_api_limit` to validate authentication and show quota. It makes one API request.

## SKU analytics
Use `MPStatsClient.sku_report(marketplace, sku, report, d1=..., d2=...)`.
- WB prefix: `/api/analytics/v1/wb/items/{sku}`
- Ozon prefix: `/api/analytics/v1/oz/items/{sku}`
- SKU report names are allow-listed in the client.
- Date parameters are ISO dates. Do not query until the exact seller SKU/article ID is populated in `config/tracked_products.yaml`.

## Quota and reliability
API quota depends on subscription. A 429 response is handled using `Retry-After` when supplied. Retry count is intentionally low. Scheduled bulk jobs must inspect quota first and batch requests; do not run frequent scans until quota budget is measured.

## Data boundaries
MPSTATS external analytics estimates competitor and market metrics. Seller cabinet data connected to MPSTATS is a distinct source for own sales, orders and stock. Keep source type, marketplace, period and fetched timestamp on every persisted record.

## Verified API references
Endpoint paths, authentication header, quota endpoint, WB SKU report names and Ozon SKU report names are based on the MPSTATS-maintained public repository `mpstats-io/claude-code-skills`. The logged-in account API documentation remains authoritative for plan access and endpoint-specific payload requirements.
