import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

DB_PATH = Path(os.getenv("DB_PATH", ROOT / "data" / "github_trending.db"))
REPORT_DIR = Path(os.getenv("REPORT_DIR", ROOT / "reports"))
REQUEST_TIMEOUT = int(os.getenv("REQUEST_TIMEOUT", "30"))
USER_AGENT = os.getenv("USER_AGENT", "github-trending-agent/1.0")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()

# Optional explicit Clash HTTP/mixed proxy. Example: http://127.0.0.1:7890
# When empty, Requests uses standard HTTP_PROXY/HTTPS_PROXY environment variables,
# or connects directly (which is appropriate when Clash TUN mode is working).
GITHUB_PROXY = os.getenv("GITHUB_PROXY", "").strip()
AVATAR_TIMEOUT = int(os.getenv("AVATAR_TIMEOUT", "25"))
AVATAR_RETRIES = max(0, int(os.getenv("AVATAR_RETRIES", "2")))
AVATAR_WORKERS = max(1, int(os.getenv("AVATAR_WORKERS", "3")))
# Known GitHub avatar CDN addresses used only as a verified-TLS fallback when
# the normal DNS/proxy path returns a hostname-mismatch certificate.
GITHUB_AVATAR_IPS = tuple(
    ip.strip() for ip in os.getenv(
        "GITHUB_AVATAR_IPS",
        "185.199.108.133,185.199.109.133,185.199.110.133,185.199.111.133",
    ).split(",") if ip.strip()
)
