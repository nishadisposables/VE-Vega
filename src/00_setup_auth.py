#!/usr/bin/env python
"""Interactive setup wizard for YouTube and Meta (Facebook Page + Instagram Business).

Never hardcodes credentials: they come from .env / client_secret.json prompts.
"""
import sys
from pathlib import Path

import dotenv
import requests
from google_auth_oauthlib import flow
from google.oauth2.credentials import Credentials

ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT / ".env"
GRAPH = "https://graph.facebook.com/v27.0"
REQUIRED_PERMISSIONS = [
    "youtube.upload",
    "yt-analytics.readonly",
    "instagram_basic",
    "instagram_content_publish",
    "instagram_manage_insights",
    "pages_show_list",
    "pages_read_engagement",
    "pages_manage_posts",
]


def load_env() -> dict:
    if ENV_PATH.exists():
        return dict(dotenv.dotenv_values(ENV_PATH))
    return {}


ENV = load_env()


def get_env(key, default=None):
    if key in ENV and ENV[key] not in (None, ""):
        return ENV[key]
    return default


def require_value(prompt):
    v = input(prompt).strip()
    if not v:
        print("[!] Empty value.")
        sys.exit(1)
    return v


def check_client_secret() -> Path:
    rel = get_env("YOUTUBE_CLIENT_SECRETS_FILE", "client_secret.json")
    p = ROOT / rel
    if not p.is_file():
        print(f"[!] client_secret.json not found at {p}")
        print("    Download OAuth 2.0 Client Secret JSON from Google Cloud Console.")
        sys.exit(1)
    return p


def run_youtube_oauth() -> None:
    """Run InstalledAppFlow for YouTube upload + analytics readonly scopes."""
    secret_path = check_client_secret()
    scopes = [
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/yt-analytics.readonly",
    ]
    print(f"[*] Loading client secret from {secret_path}")
    flow_inst = flow.InstalledAppFlow.from_client_secrets_file(str(secret_path), scopes)
    creds = flow_inst.run_local_server(port=0)
    token_path = ROOT / "token.json"
    with open(token_path, "w") as f:
        f.write(creds.to_json())
    print(f"[OK] YouTube OAuth token saved to {token_path}")


def exchange_meta_token(user_token: str, app_id: str, app_secret: str) -> str:
    """Exchange a temporary Meta user token for a 60-day Long-Lived User Token."""
    params = {
        "grant_type": "fb_exchange_token",
        "client_id": app_id,
        "client_secret": app_secret,
        "fb_exchange_token": user_token,
    }
    r = requests.get(f"{GRAPH}/oauth/access_token", params=params, timeout=30)
    r.raise_for_status()
    data = r.json()
    if "access_token" not in data:
        raise RuntimeError(f"Meta exchange failed: {data}")
    return data["access_token"]


def discover_meta_accounts(long_token: str) -> list:
    """Fetch pages and their linked Instagram Business accounts."""
    headers = {"Authorization": f"Bearer {long_token}"}
    params = {"fields": "id,name,access_token,instagram_business_account"}
    r = requests.get(f"{GRAPH}/me/accounts", headers=headers, params=params, timeout=30)
    r.raise_for_status()
    data = r.json()
    accounts = []
    for acc in data.get("data", []):
        ig = acc.get("instagram_business_account")
        accounts.append(
            {
                "page_id": acc.get("id"),
                "page_name": acc.get("name"),
                "page_token": acc.get("access_token"),
                "ig_user_id": (ig or {}).get("id"),
            }
        )
    return accounts


def save_env_updates(updates: dict) -> None:
    """Write selected discovered secrets into .env without clobbering the rest."""
    lines = []
    for line in ENV_PATH.read_text().splitlines() if ENV_PATH.exists() else []:
        key, sep, _ = line.partition("=")
        if key in updates and key not in ("FB_PAGE_ID", "META_PAGE_TOKEN", "IG_USER_ID"):
            continue
        lines.append(line)
    for k, v in updates.items():
        lines.append(f"{k}={v}")
    ENV_PATH.write_text("\n".join(lines) + "\n")
    print(f"[OK] Updated {ENV_PATH}")


def run_meta_wizard() -> None:
    user_token = require_value("Enter temporary Meta Graph API Explorer user token: ")
    app_id = get_env("META_APP_ID") or require_value("Enter META_APP_ID: ")
    app_secret = get_env("META_APP_SECRET") or require_value("Enter META_APP_SECRET: ")
    print("[*] Exchanging user token for 60-day long-lived token...")
    long_token = exchange_meta_token(user_token, app_id, app_secret)
    accounts = discover_meta_accounts(long_token)
    if not accounts:
        print("[!] No Facebook accounts found with linked Instagram Business accounts.")
        return
    updates = {}
    for acc in accounts:
        print(f"[!] Found page: {acc['page_name']} (id={acc['page_id']})")
        if acc.get("ig_user_id"):
            print(f"    Linked Instagram Business Account: {acc['ig_user_id']}")
        updates["FB_PAGE_ID"] = acc["page_id"]
        updates["META_PAGE_TOKEN"] = acc.get("page_token") or ""
        updates["IG_USER_ID"] = acc["ig_user_id"] or ""
    save_env_updates(updates)
    print("\n[!] Required permissions checklist (verify on each app):")
    for perm in REQUIRED_PERMISSIONS:
        print(f"    - {perm}")
    print("    Done. Check .env for FB_PAGE_ID, META_PAGE_TOKEN, IG_USER_ID.")


def main() -> None:
    print("Vega Platform Setup Wizard")
    print("1. YouTube OAuth (upload + analytics readonly)")
    print("2. Meta Graph (Facebook Page + Instagram Business)")
    print("3. Both")
    choice = input("Select [1/2/3]: ").strip()
    if choice in ("1", "3"):
        run_youtube_oauth()
    if choice in ("2", "3"):
        run_meta_wizard()


if __name__ == "__main__":
    main()

