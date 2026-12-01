"""python -m app: serve on :8000 with waitress (one process, so the per-account locks hold)."""
import os

from waitress import serve

from .main import app

serve(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")), threads=8,
      trusted_proxy="*", trusted_proxy_headers={"x-forwarded-for", "x-forwarded-proto"}, ident="usage-board")
