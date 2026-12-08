#!/usr/bin/env python
"""Fetch 24h & 72h performance from YouTube, Instagram, Facebook Graph APIs.
Computes normalized engagement + retention score and stores rows in memory/vega.db."""
import json, sys, time
from pathlib import Path
import dotenv
import requests

ROOT = Path(__file__).resolve().parents[1]
ENV = dict(dotenv.dotenv_values(ROOT / ".env")) if (ROOT / ".env").exists() else {}
sys.path.insert(0, str(ROOT))
from memory import db as vega_db  # noqa: E402

GRAPH = "https://graph.facebook.com/v27.0"


def _get_json(url, params=None, retries=2):
    for attempt in range(retries + 1):
        try:
            r = requests.get(url, params=params, timeout=30)
            if r.status_code == 429:
                time.sleep(4)
                continue
            r.raise_for_status()
            return r.json()
        except Exception as e:
            if attempt == retries:
                print(f"[!] GET failed {url}: {e}")
                return {}
            time.sleep(4)
    return {}


def fetch_youtube_metrics(video_id):
    """YouTube Data API v3 stats for a video id."""
    api_key = ENV.get("YOUTUBE_API_KEY", "")
    out = {"views": 0, "engaged_views": 0, "average_view_duration": 0, "average_view_percentage": 0}
    if not video_id or not api_key:
        return out
    try:
        from googleapiclient.discovery import build
        yt = build("youtube", "v3", developerKey=api_key)
        req = yt.videos().list(part="statistics", id=video_id)
        resp = req.execute()
        items = resp.get("items", [])
        if items:
            stats = items[0].get("statistics", {})
            views = int(stats.get("viewCount", 0))
            likes = int(stats.get("likeCount", 0))
            out = {
                "views": views,
                "engaged_views": likes,
                "average_view_duration": 0,
                "average_view_percentage": 0,
            }
    except Exception as e:
        print(f"[!] YouTube metrics error: {e}")
    return out


def fetch_instagram_metrics(ig_id):
    if not ig_id:
        return {"views": 0, "reach": 0, "saved": 0, "shares": 0, "reels_skip_rate": 0}
    token = ENV.get("META_USER_TOKEN", "")
    out = {"views": 0, "reach": 0, "saved": 0, "shares": 0, "reels_skip_rate": 0}
    if not token:
        return out
    try:
        url = f"{GRAPH}/{ig_id}/insights"
        params = {
            "metric": "reels_play_rate,reels_skip_rate,reels_saved,reels_shares,reels_organic_reach",
            "access_token": token,
        }
        data = _get_json(url, params)
        for val in data.get("data", []):
            name = val.get("name", "")
            values = val.get("values", [])
            if values:
                v = values[0].get("value", 0)
                if name == "reels_play_rate":
                    out["views"] = v
                elif name == "reels_skip_rate":
                    out["reels_skip_rate"] = v
                elif name == "reels_saved":
                    out["saved"] = v
                elif name == "reels_shares":
                    out["shares"] = v
                elif name == "reels_organic_reach":
                    out["reach"] = v
    except Exception as e:
        print(f"[!] Instagram metrics error: {e}")
    return out


def fetch_facebook_metrics(fb_id):
    if not fb_id:
        return {"blue_reels_play_count": 0, "post_video_avg_time_watched": 0, "post_video_retention_graph": 0}
    token = ENV.get("META_PAGE_TOKEN", "")
    out = {"blue_reels_play_count": 0, "post_video_avg_time_watched": 0, "post_video_retention_graph": 0}
    if not token:
        return out
    try:
        url = f"{GRAPH}/{fb_id}/insights"
        params = {
            "metric": "blue_reels_play_count,post_video_avg_time_watched,post_video_retention_graph",
            "access_token": token,
        }
        data = _get_json(url, params)
        for val in data.get("data", []):
            name = val.get("name", "")
            values = val.get("values", [])
            if values:
                v = values[0].get("value", 0)
                if name == "blue_reels_play_count":
                    out["blue_reels_play_count"] = v
                elif name == "post_video_avg_time_watched":
                    out["post_video_avg_time_watched"] = v
                elif name == "post_video_retention_graph":
                    out["post_video_retention_graph"] = v
    except Exception as e:
        print(f"[!] Facebook metrics error: {e}")
    return out


def _norm(v, cap=100.0):
    try:
        return min(max(float(v or 0), 0.0), cap)
    except Exception:
        return 0.0


def main():
    conn = vega_db.get_conn()
    cur = conn.cursor()
    cur.execute(
        "SELECT v.id, v.yt_id, v.ig_id, v.fb_id FROM videos v WHERE v.status='published' ORDER BY v.created_at DESC LIMIT 20"
    )
    rows = cur.fetchall()
    for row in rows:
        vid = row["id"]
        yt_id = row["yt_id"]
        ig_id = row["ig_id"]
        fb_id = row["fb_id"]

        yt = fetch_youtube_metrics(yt_id)
        ig = fetch_instagram_metrics(ig_id)
        fb = fetch_facebook_metrics(fb_id)

        for hour in (24, 72):
            yt_score = _norm(yt["average_view_percentage"]) * 0.4 + _norm(yt["engaged_views"] / max(yt["views"], 1) * 100) * 0.3
            cur.execute(
                "INSERT OR REPLACE INTO metrics (video_id, platform, hours_since_post, views, engaged_views, avg_watch_sec, retention_pct, skip_rate, shares, saves, score) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (vid, "youtube", hour, yt.get("views", 0), yt.get("engaged_views", 0), yt.get("average_view_duration", 0), yt.get("average_view_percentage", 0), 0, 0, 0, yt_score),
            )
            ig_score = _norm(ig.get("reach", 0)) * 0.25 + _norm(ig.get("saved", 0)) * 0.25 + _norm(ig.get("shares", 0)) * 0.25 + (100 - _norm(ig.get("reels_skip_rate", 0))) * 0.25
            cur.execute(
                "INSERT OR REPLACE INTO metrics (video_id, platform, hours_since_post, views, engaged_views, avg_watch_sec, retention_pct, skip_rate, shares, saves, score) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (vid, "instagram", hour, ig.get("views", 0), 0, 0, 0, ig.get("reels_skip_rate", 0), ig.get("shares", 0), ig.get("saved", 0), ig_score),
            )
            fb_score = _norm(fb.get("blue_reels_play_count", 0)) * 0.4 + _norm(fb.get("post_video_avg_time_watched", 0)) * 0.3 + _norm(fb.get("post_video_retention_graph", 0)) * 0.3
            cur.execute(
                "INSERT OR REPLACE INTO metrics (video_id, platform, hours_since_post, views, engaged_views, avg_watch_sec, retention_pct, skip_rate, shares, saves, score) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (vid, "facebook", hour, fb.get("blue_reels_play_count", 0), 0, fb.get("post_video_avg_time_watched", 0), fb.get("post_video_retention_graph", 0), 0, 0, 0, fb_score),
            )
    conn.commit()
    conn.close()
    print("[OK] Metrics fetched and stored.")


if __name__ == "__main__":
    main()


if __name__ == "__main__":
    main()
