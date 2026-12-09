#!/usr/bin/env python
"""Hybrid Topic & Hinglish Scene Script Generator.

Adds orientation + subtitle-mode config and optional beat metadata per scene.
Backward compatible: all existing JSON keys preserved; new fields are optional.
"""
import json, os, sys, time, random, re
from pathlib import Path
import dotenv
import requests
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
MEMORY_DIR = ROOT / "memory"
STRATEGY_PATH = MEMORY_DIR / "strategy.json"
DB_PATH = MEMORY_DIR / "vega.db"
TOPICS_Q = MEMORY_DIR / "topics_queue.txt"
OUTPUT_DIR = ROOT / "output"

dotenv.load_dotenv(ROOT / ".env", override=False)

MODEL = os.getenv("OPENROUTER_MODEL", "google/gemma-4-31b-it:free")
FALLBACK = os.getenv("OPENROUTER_FALLBACK_MODEL", "openrouter/free")
API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

SCENE_TYPES = ["hook_card", "stat_counter", "bar_chart", "comparison_split", "step_flow"]
BEAT_TYPES = ["callout", "stat_pop", "chart_anim", "split_compare", "flow_steps", "broll_cutaway"]
VALID_ORIENTATION = ("vertical", "horizontal")
VALID_SUBTITLE_MODE = ("hinglish", "english", "none")  # Devanagari Hindi omitted per .clinerules 02


def load_strategy():
    if STRATEGY_PATH.exists():
        return json.loads(STRATEGY_PATH.read_text())
    return {
        "language_mode": "hinglish",
        "video_mode": "faceless",
        "orientation": "vertical",
        "subtitle_mode": "hinglish",
        "target_duration_sec": 40,
        "words_per_minute": 155,
        "content_pillars": [],
        "top_hook_styles": [],
        "visual_themes": [],
        "avoid_patterns": [],
    }


def pick_topic():
    if TOPICS_Q.exists():
        lines = TOPICS_Q.read_text().splitlines()
        for i, l in enumerate(lines):
            s = l.strip()
            if s and not s.startswith("[USED]"):
                lines[i] = "[USED] " + s
                TOPICS_Q.write_text("\n".join(lines) + "\n")
                return s
    st = load_strategy()
    pillars = st.get("content_pillars") or ["general"]
    return random.choice(pillars)


def openrouter_generate(prompt, model, api_key, max_retries=2, backoff=4):
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    body = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a short-form video script generator. Return ONLY valid JSON with keys: Do not use emojis or non-ASCII symbols in any string field. "
                    "'narration' (string, Roman-script Hinglish, never Devanagari), "
                    "'scenes' (list of objects with title, number, label, duration_sec; "
                    "titles among hook_card, stat_counter, bar_chart, comparison_split, step_flow; "
                    "total duration equals target_duration_sec), "
                    "'platforms' (object with youtube, instagram, facebook; each has title, description, hashtags). "
                ),
            },
            {"role": "user", "content": prompt},
        ],
    }
    for attempt in range(max_retries):
        r = requests.post(OPENROUTER_URL, headers=headers, json=body, timeout=60)
        if r.status_code == 429:
            if attempt < max_retries - 1:
                wait = backoff * (attempt + 1)
                print(f"[!] HTTP 429 on attempt {attempt+1}, backing off {wait}s")
                time.sleep(wait)
                continue
            raise RuntimeError("OpenRouter rate-limited after max retries")
        r.raise_for_status()
        data = r.json()
        content = data["choices"][0]["message"]["content"]
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            content = content.replace("```json", "").replace("```", "").strip()
            return json.loads(content)
    raise RuntimeError("OpenRouter failed")


def fallback_script(topic, st):
    target = st.get("target_duration_sec", 40)
    n = len(SCENE_TYPES)
    durs = [round(target / n, 2) for _ in range(n)]
    durs[-1] = round(target - sum(durs[:-1]), 2)
    scenes = [
        {
            "title": t,
            "number": i + 1,
            "label": t.replace("_", " ").title(),
            "duration_sec": durs[i],
        }
        for i, t in enumerate(SCENE_TYPES)
    ]
    return {
        "narration": f"Aaj ke topic hai: {topic}. Sab kuch Roman script Hinglish mein.",
        "scenes": scenes,
        "platforms": {
            p: {
                "title": topic,
                "description": f"Vega auto-generated short on {topic}",
                "hashtags": "#Vega #Hinglish #Shorts",
            }
            for p in ["youtube", "instagram", "facebook"]
        },
    }


def normalize_scenes(scenes, target_sec):
    if not scenes:
        return fallback_script("fallback", {"target_duration_sec": target_sec})["scenes"]
    total = sum(float(s.get("duration_sec", 0)) for s in scenes)
    if abs(total - target_sec) > 0.5:
        n = len(scenes)
        for i, s in enumerate(scenes):
            s["duration_sec"] = round(target_sec / n, 2)
        scenes[-1]["duration_sec"] = round(target_sec - sum(s["duration_sec"] for s in scenes[:-1]), 2)
    return scenes


def enrich_scenes(scenes):
    """Add optional beat metadata per scene: beat_type, accent_color, key_phrase, focus_x/focus_y."""
    # Map scene title -> beat_type, accent_color, default key_phrase, default focus
    mapping = {
        "hook_card":      {"beat_type": "callout",        "accent_color": "#FFC800", "key_phrase": "Hook",       "focus_x": 0.5, "focus_y": 0.3},
        "stat_counter":   {"beat_type": "stat_pop",       "accent_color": "#00B4FF", "key_phrase": "Stat",       "focus_x": 0.5, "focus_y": 0.5},
        "bar_chart":      {"beat_type": "chart_anim",     "accent_color": "#00C860", "key_phrase": "Chart",      "focus_x": 0.5, "focus_y": 0.5},
        "comparison_split":{"beat_type": "split_compare", "accent_color": "#FF6B6B", "key_phrase": "Compare",    "focus_x": 0.5, "focus_y": 0.5},
        "step_flow":      {"beat_type": "flow_steps",     "accent_color": "#AA66FF", "key_phrase": "Step",       "focus_x": 0.5, "focus_y": 0.5},
        "broll_cutaway":  {"beat_type": "broll_cutaway",  "accent_color": "#FFFFFF", "key_phrase": "B-roll",     "focus_x": 0.5, "focus_y": 0.5},
    }
    for s in scenes:
        t = s.get("title", "")
        meta = mapping.get(t, mapping["hook_card"])
        s.setdefault("beat_type", meta["beat_type"])
        s.setdefault("accent_color", meta["accent_color"])
        s.setdefault("key_phrase", meta["key_phrase"])
        s.setdefault("focus_x", meta["focus_x"])
        s.setdefault("focus_y", meta["focus_y"])
    return scenes


def ascii_safe(s: str) -> str:
    """Replace non-ASCII characters and Windows-unsafe characters with underscore for safe filenames."""
    # Replace non-ASCII characters
    s = re.sub(r"[^\x20-\x7E]+", "_", s)
    # Replace Windows-unsafe characters (space, :, <, >, \", /, \\, |, ?, *, and control chars)
    s = re.sub(r'[<>:"/\\|?*\s]+', '_', s)
    return s.strip("_")


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Generate script JSON for Vega")
    ap.add_argument("--orientation", choices=VALID_ORIENTATION, help="vertical or horizontal")
    ap.add_argument("--subtitle-mode", choices=VALID_SUBTITLE_MODE, help="hinglish|hindi|english|none")
    ap.add_argument("--topic", help="Override topic from queue/strategy")
    args = ap.parse_args()

    st = load_strategy()
    # CLI overrides strategy
    if args.orientation:
        st["orientation"] = args.orientation
    if args.subtitle_mode:
        st["subtitle_mode"] = args.subtitle_mode
    # Persist to strategy.json for downstream stages
    STRATEGY_PATH.write_text(json.dumps(st, indent=2), encoding="utf-8")

    topic = args.topic or pick_topic()
    target_sec = st.get("target_duration_sec", 40)
    prompt = (
        f"Generate a short-form video script for topic: {topic}. "
        f"language_mode: {st.get('language_mode','hinglish')}. "
        f"subtitle_mode: {st.get('subtitle_mode','hinglish')}. "
        f"orientation: {st.get('orientation','vertical')}. "
        f"target_duration_sec: {target_sec}. "
        "Return ONLY valid JSON."
    )
    model = MODEL if (MODEL and API_KEY) else FALLBACK
    try:
        script = openrouter_generate(prompt, model, API_KEY)
        print(f"[OK] OpenRouter generated script for topic: {topic}")
    except Exception as e:
        print(f"[!] OpenRouter unavailable ({e}); using fallback template.")
        script = fallback_script(topic, st)

    script["scenes"] = normalize_scenes(script.get("scenes", []), target_sec)
    for i, s in enumerate(script["scenes"]):
        s.setdefault("title", SCENE_TYPES[min(i, len(SCENE_TYPES) - 1)])
        s["number"] = i + 1

    # Add beat metadata and orientation/subtitle_mode for downstream
    script["scenes"] = enrich_scenes(script["scenes"])
    script["orientation"] = st.get("orientation", "vertical")
    script["subtitle_mode"] = st.get("subtitle_mode", "hinglish")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    safe = ascii_safe(topic)
    out = OUTPUT_DIR / f"script_{safe}.json"
    out.write_text(json.dumps(script, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[OK] Script written to {out}")
    print(json.dumps(script, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()