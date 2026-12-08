\# API Resilience \& Security



\- \*\*Secrets Hygiene:\*\* Never hardcode API keys, tokens, or IDs in Python files or Markdown. Read all credentials via `python-dotenv` from `.env` or local `client\_secret.json` / `token.json`.

\- \*\*OpenRouter Free-Tier Safety:\*\*

&#x20; - Use `OPENROUTER\_MODEL` from `.env` with automatic fallback to `OPENROUTER\_FALLBACK\_MODEL` (`openrouter/free`).

&#x20; - Cap retries at 2 attempts with a 4-second backoff on HTTP `429` errors so rate limits do not burn daily quota.

\- \*\*Platform Upload Standards:\*\*

&#x20; - YouTube uploads must default to `privacyStatus="unlisted"` unless `--public` is explicitly passed.

&#x20; - Instagram Reels must use Meta Graph API v27.0 3-step resumable upload (`rupload.facebook.com`) for local MP4 files.

&#x20; - Facebook Reels must use Page 3-phase `video\_reels` upload (`POST /{fb-page-id}/video\_reels`).

