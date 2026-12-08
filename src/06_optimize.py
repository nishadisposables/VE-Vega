#!/usr/bin/env python
"""Self-improving optimizer.

Queries the last 10-15 scored videos in vega.db, sends a structured performance
summary to OpenRouter (max 2 retries / 4s backoff on 429), and updates
memory/strategy.json."""
import json, sys, time
from pathlib import Path

import dotenv
import requests

ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT / ".env"
ENV = dict(dotenv.dotenv_values(ENV_PATH)) if ENV_PATH.exists() else {}
sys.path.insert(0, str(ROOT))
from memory import db as vega_db  # noqa: E402

STRATEGY = ROOT / "memory" / "strategy.json"
OPENROUTER_MODEL = ENV.get("OPENROUTER_MODEL", "google/gemma-4-31b-it:free")
FALLBACK = ENV.get("OPENROUTER_FALLBACK_MODEL", "openrouter/free")
API_KEY = ENV.get("OPENROUTER_API_KEY", "")


def load_strategy():
    if STRATEGY.exists():
        return json.loads(STRATEGY.read_text())
    return {
        "language_mode": "hinglish",
        "video_mode": "faceless",
        "target_duration_sec": 40,
        "words_per_minute": 155,
        "content_pillars": [],
        "top_hook_styles": [],
        "visual_themes": [],
        "avoid_patterns": [],
    }


def save_strategy(st):
    STRATEGY.write_text(json.dumps(st, indent=2))


def get_last_scored_videos():
    conn = vega_db.get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT m.video_id, m.platform, m.score, m.views, m.retention_pct,
               v.pillar, v.hook_style, v.visual_theme, v.video_mode
        FROM metrics m
        JOIN videos v ON v.id = m.video_id
        ORDER BY m.score DESC
        LIMIT 15
        """
    )
    rows = cur.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def build_summary(videos):
    if not videos:
        return {"avg_score": 0, "count": 0, "platform_breakdown": {}, "recent_pillars": [], "recent_hooks": []}
    scores = [v["score"] or 0 for v in videos]
    by_platform = {}
    for v in videos:
        by_platform.setdefault(v["platform"], []).append(v)
    breakdown = {}
    for p, vs in by_platform.items():
        breakdown[p] = {
            "avg_score": sum(v["score"] or 0 for v in vs) / len(vs),
            "avg_retention": sum(v["retention_pct"] or 0 for v in vs) / len(vs),
            "total_views": sum(v["views"] or 0 for v in vs),
        }
    return {
        "avg_score": sum(scores) / len(scores),
        "count": len(videos),
        "platform_breakdown": breakdown,
        "recent_pillars": list({v.get("pillar") for v in videos if v.get("pillar")}),
        "recent_hooks": list({v.get("hook_style") for v in videos if v.get("hook_style")}),
    }


def openrouter_call(summary):
    if not API_KEY:
        return None
    model = OPENROUTER_MODEL if API_KEY else FALLBACK
    headers = {"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"}
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "You are a short-form video strategy optimizer. Output ONLY valid JSON with keys: content_pillars (list of strings), top_hook_styles (list), words_per_minute (int), target_duration_sec (int), visual_themes (list), avoid_patterns (list)."},
            {"role": "user", "content": json.dumps(summary)},
        ],
    }
    last_err = None
    for attempt in range(3):  # max 2 retries
        try:
            r = requests.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json=payload, timeout=30)
            if r.status_code == 429:
                last_err = "rate limited"
                time.sleep(4)
                continue
            r.raise_for_status()
            data = r.json()
            return data["choices"][0]["message"]["content"]
        except Exception as e:
            last_err = str(e)
            if attempt < 2:
                time.sleep(4)
    print(f"[!] OpenRouter unavailable ({last_err}); keeping existing strategy.")
    return None


def update_strategy_from_llm(updates, st):
    if not updates:
        return st
    for key in ("content_pillars", "top_hook_styles", "visual_themes", "avoid_patterns"):
        if key in updates and isinstance(updates[key], list):
            st[key] = updates[key]
    if "words_per_minute" in updates:
        st["words_per_minute"] = int(updates["words_per_minute"])
    if "target_duration_sec" in updates:
        st["target_duration_sec"] = int(updates["target_duration_sec"])
    if "video_mode_weights" in updates:
        st["video_mode_weights"] = updates["video_mode_weights"]
    return st


def main():
    st = load_strategy()
    videos = get_last_scored_videos()
    summary = build_summary(videos)
    llm_text = openrouter_call(summary)
    updates = None
    if llm_text:
        try:
            updates = json.loads(llm_text)
        except Exception:
            start = llm_text.find("{")
            end = llm_text.rfind("}")
            if start != -1 and end != -1:
                try:
                    updates = json.loads(llm_text[start:end + 1])
                except Exception:
                    updates = None
    st = update_strategy_from_llm(updates, st)
    save_strategy(st)
    print(f"[OK] Strategy updated. Summarized {len(videos)} scored videos.")


if __name__ == "__main__":
    main()
