import argparse
import json
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def request(url: str, api_key: str | None = None):
    headers = {"X-API-Key": api_key} if api_key else {}
    with urlopen(Request(url, headers=headers), timeout=5) as response:
        return response.status, response.headers, response.read()


def main():
    parser = argparse.ArgumentParser(description="Smoke-check a running MIND-OS deployment.")
    parser.add_argument("base_url", help="Deployment origin, such as https://mindos.example")
    parser.add_argument("--api-key", help="Optional API key for an authenticated identity check.")
    args = parser.parse_args()
    base_url = args.base_url.rstrip("/")

    for path in ("/health", "/ready"):
        status, headers, body = request(f"{base_url}{path}")
        if status != 200:
            raise RuntimeError(f"{path} returned HTTP {status}.")
        print(f"{path}: HTTP {status}")
        if path == "/ready" and json.loads(body).get("status") != "ready":
            raise RuntimeError("Readiness response was not ready.")
        if headers.get("X-Content-Type-Options") != "nosniff":
            raise RuntimeError(f"{path} is missing the expected security header.")

    if args.api_key:
        status, _, body = request(f"{base_url}/auth/me", args.api_key)
        if status != 200:
            raise RuntimeError(f"/auth/me returned HTTP {status}.")
        identity = json.loads(body)
        if identity.get("authentication") != "api_key":
            raise RuntimeError("Identity response did not confirm API-key authentication.")
        print(f"/auth/me: authenticated role={identity['role']} tenant={identity['tenant_id']}")


if __name__ == "__main__":
    try:
        main()
    except (HTTPError, URLError, TimeoutError, RuntimeError, json.JSONDecodeError) as error:
        print(f"Smoke check failed: {error}", file=sys.stderr)
        sys.exit(1)
