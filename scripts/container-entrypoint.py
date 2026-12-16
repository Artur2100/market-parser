"""Container startup: apply DB migrations/catalog sync, then serve the read-only API.

No MPSTATS calls or Telegram messages are sent during startup.
"""
import os
import sys
from pathlib import Path

# Running a script from /app/scripts puts that directory on sys.path, not /app.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

if not os.getenv("API_ACCESS_TOKEN", "").strip():
    print("API_ACCESS_TOKEN is required; refusing to start.", file=sys.stderr)
    raise SystemExit(2)

if len(os.getenv("API_ACCESS_TOKEN", "")) < 32:
    print("API_ACCESS_TOKEN must contain at least 32 characters.", file=sys.stderr)
    raise SystemExit(2)

from app.db.bootstrap import bootstrap_database

count = bootstrap_database()
print(f"Database initialized; synchronized {count} marketplace listings.")

import uvicorn

uvicorn.run(
    "app.api:app",
    host="0.0.0.0",
    port=int(os.getenv("PORT", "8000")),
    proxy_headers=True,
    forwarded_allow_ips=os.getenv("FORWARDED_ALLOW_IPS", "127.0.0.1"),
)
