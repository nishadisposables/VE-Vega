"""Vega persistent state: SQLite schema initializer and connection helper.

Tables:
    videos  - one row per generated/published video.
    metrics - per-platform performance snapshots used by the optimizer.

Run ``python memory/db.py`` to (re)create the database and tables idempotently.
"""
from pathlib import Path
import sqlite3

MEMORY_DIR = Path(__file__).resolve().parent
DB_PATH = MEMORY_DIR / "vega.db"

VIDEO_TOPIC_SOURCES = ("manual_queue", "auto_pillar")
VIDEO_MODES = ("face", "faceless")
LANGUAGE_MODES = ("hinglish", "hindi", "english")
PLATFORMS = ("youtube", "instagram", "facebook")


def get_conn() -> sqlite3.Connection:
    """Return a connection to vega.db with row access by column name."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> Path:
    """Create the database and both tables if they do not already exist."""
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    conn = get_conn()
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS videos (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at    TEXT    NOT NULL DEFAULT (datetime('now')),
            pillar        TEXT    NOT NULL,
            topic_source  TEXT    NOT NULL DEFAULT 'manual_queue'
                          CHECK (topic_source IN ('manual_queue', 'auto_pillar')),
            topic         TEXT    NOT NULL,
            video_mode    TEXT    NOT NULL DEFAULT 'faceless'
                          CHECK (video_mode IN ('face', 'faceless')),
            language_mode TEXT    NOT NULL DEFAULT 'hinglish'
                          CHECK (language_mode IN ('hinglish', 'hindi', 'english')),
            hook_style    TEXT    DEFAULT '',
            visual_theme  TEXT    DEFAULT '',
            duration_sec  INTEGER,
            wpm           INTEGER,
            yt_id         TEXT,
            ig_id         TEXT,
            fb_id         TEXT,
            file_path     TEXT,
            status        TEXT    NOT NULL DEFAULT 'draft'
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS metrics (
            video_id         INTEGER NOT NULL,
            platform         TEXT    NOT NULL
                             CHECK (platform IN ('youtube', 'instagram', 'facebook')),
            hours_since_post REAL    NOT NULL,
            views            INTEGER DEFAULT 0,
            engaged_views    INTEGER DEFAULT 0,
            avg_watch_sec    REAL    DEFAULT 0,
            retention_pct    REAL    DEFAULT 0,
            skip_rate        REAL    DEFAULT 0,
            shares           INTEGER DEFAULT 0,
            saves            INTEGER DEFAULT 0,
            score            REAL    DEFAULT 0,
            PRIMARY KEY (video_id, platform, hours_since_post)
        )
        """
    )

    conn.commit()
    conn.close()
    return DB_PATH


if __name__ == "__main__":
    path = init_db()
    print(f"Database initialised at {path}")
