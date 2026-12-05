"""Settings from environment variables or config.local.json (git-ignored).

config.local.json, in the project root:
{
  "alpaca_key_id": "PK...",
  "alpaca_secret_key": "...",
  "sec_user_agent": "sp500-screener/1.0 personal-research"
}
Environment variables ALPACA_API_KEY_ID / ALPACA_API_SECRET_KEY / SEC_USER_AGENT win.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.local.json"


def _file() -> dict:
    try:
        return json.loads(CONFIG_PATH.read_text()) if CONFIG_PATH.exists() else {}
    except json.JSONDecodeError:
        return {}


def alpaca_keys() -> tuple[str, str] | None:
    f = _file()
    key = os.environ.get("ALPACA_API_KEY_ID") or f.get("alpaca_key_id")
    secret = os.environ.get("ALPACA_API_SECRET_KEY") or f.get("alpaca_secret_key")
    if key and secret and "..." not in key:
        return key, secret
    return None


def sec_user_agent() -> str:
    return os.environ.get("SEC_USER_AGENT") or _file().get("sec_user_agent") or "sp500-screener/1.0 personal-research"
