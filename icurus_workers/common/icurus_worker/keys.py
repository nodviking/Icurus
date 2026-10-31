"""Generate a worker token and signing secret: ``python -m icurus_worker.keys terra``.

Put the two values in the worker's Kaggle Secrets and in the backend .env; never commit them."""

from __future__ import annotations

import secrets
import sys


def main() -> None:
    name = (sys.argv[1] if len(sys.argv) > 1 else "terra").lower()
    token, secret = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    print(f"# Kaggle Secrets of the {name} notebook\nICURUS_WORKER_TOKEN={token}\nICURUS_WORKER_SECRET={secret}\n")
    print(f"# backend .env\nICURUS_WORKER_{name.upper()}_TOKEN={token}\nICURUS_WORKER_{name.upper()}_SECRET={secret}")
    print(f"ICURUS_WORKER_{name.upper()}_URL=https://<static-domain-of-the-{name}-ngrok-account>")


if __name__ == "__main__":
    main()
