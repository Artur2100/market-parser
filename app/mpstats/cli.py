"""Manual MPSTATS connectivity/quota check: python -m app.mpstats.cli"""
import json
import logging

from app.mpstats.client import MPStatsAPIError, MPStatsClient, MPStatsConfigError

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")


def main():
    try:
        client = MPStatsClient()
        result = client.account_limits()
        print(json.dumps({"status": "connected", "quota": result}, ensure_ascii=False, indent=2))
    except MPStatsConfigError as exc:
        print(json.dumps({"status": "not_configured", "message": str(exc)}, ensure_ascii=False))
        raise SystemExit(2)
    except MPStatsAPIError as exc:
        print(json.dumps({
            "status": "error",
            "http_status": exc.status_code,
            "message": str(exc),
            "retry_after_seconds": exc.retry_after,
        }, ensure_ascii=False))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
