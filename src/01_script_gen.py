#!/usr/bin/env python
"""Hybrid Topic & Hinglish Scene Script Generator."""
import json, os, sys, time, random
from pathlib import Path
import dotenv
import requests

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


def load_strategy():
    if STRATEGY_PATH.exists():
        return json.loads(STRATEGY_PATH.read_text())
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
                    "You are a short-form video script generator. Return ONLY valid JSON with keys: "
                    "'narration' (string, Roman-script Hinglish, never Devanagari), "
                    "'scenes' (list of objects with title, number, label, duration_sec; "
                    "titles among hook_card, stat_counter, bar_chart, comparison_split, step_flow; "
                    "total duration equals target_duration_sec), "
                    "'platforms' (object with youtube, instagram, facebook; each has title, description, hashtags)."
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


def main():
    st = load_strategy()
    topic = pick_topic()
    target_sec = st.get("target_duration_sec", 40)
    prompt = (
        f"Generate a short-form video script for topic: {topic}. "
        f"language_mode: {st.get('language_mode','hinglish')}. "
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

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    safe = topic.replace(" ", "_").replace("/", "-").replace(":", "-")
    out = OUTPUT_DIR / f"script_{safe}.json"
    out.write_text(json.dumps(script, indent=2))
    print(f"[OK] Script written to {out}")
    print(json.dumps(script, indent=2))


if __name__ == "__main__":
    main()