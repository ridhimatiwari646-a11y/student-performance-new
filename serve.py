"""Production server — the simple way.

    python serve.py

Runs the app with Waitress, a pure-Python production web server that works the
same on Windows and Linux (no Docker, no Gunicorn, no extra services).

Settings come from .env:
    HOST (default 0.0.0.0), PORT (default 8000), THREADS (default 8)

Put it behind HTTPS (IIS, Nginx, Caddy or your college's reverse proxy) before
exposing it outside the campus network. See DEPLOYMENT.md.
"""
import os

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
os.environ.setdefault("FLASK_ENV", "production")

from waitress import serve  # noqa: E402

from app import create_app  # noqa: E402

app = create_app()

if __name__ == "__main__":
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    threads = int(os.environ.get("THREADS", "8"))
    print(f"Student Performance Analytics running on http://{host}:{port} "
          f"({os.environ['FLASK_ENV']} mode, {threads} threads). Press Ctrl+C to stop.")
    serve(app, host=host, port=port, threads=threads,
          trusted_proxy=os.environ.get("TRUSTED_PROXY") or None,
          trusted_proxy_headers="x-forwarded-for x-forwarded-proto" if os.environ.get("TRUSTED_PROXY") else None,
          clear_untrusted_proxy_headers=True)
