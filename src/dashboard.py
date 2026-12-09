#!/usr/bin/env python
"""Vega local web dashboard (Streamlit). 3 tabs:
1. Queue & Generator – add/view topics, toggle face/faceless, 3‑videos/day limit,
   preview MP4s, Publish to YouTube/IG/FB.
2. Analytics & Retention – interactive charts from vega.db.
3. Self‑Optimizer & Strategy – view strategy.json, trigger 06_optimize.py, logs."""
import streamlit as st
import sqlite3, json, os, subprocess, sys, re
from pathlib import Path
import pandas as pd
import plotly.express as px

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
MEMORY_DIR = ROOT / "memory"
DB_PATH = MEMORY_DIR / "vega.db"
STRATEGY = MEMORY_DIR / "strategy.json"
TOPICS_Q = MEMORY_DIR / "topics_queue.txt"
OUTPUT = ROOT / "output"


def videos_today_count():
    from memory.db import init_db
    if not DB_PATH.exists():
        init_db()
    conn = sqlite3.connect(str(DB_PATH))
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM videos WHERE created_at >= date('now', '-1 day')")
    c = cur.fetchone()[0]
    conn.close()
    return c


VIDEOS_TODAY = videos_today_count()

def _conn():
    return sqlite3.connect(str(DB_PATH))





def load_strategy():
    if STRATEGY.exists():
        return json.loads(STRATEGY.read_text())
    return {}


def load_topics():
    if TOPICS_Q.exists():
        return [l.strip() for l in TOPICS_Q.read_text().splitlines() if l.strip()]
    return []


def save_topics(lines):
    TOPICS_Q.write_text("\n".join(lines) + "\n")


def load_videos():
    if not DB_PATH.exists():
        return pd.DataFrame()
    conn = _conn()
    df = pd.read_sql_query("SELECT * FROM videos ORDER BY created_at DESC", conn)
    conn.close()
    return df


def load_metrics():
    if not DB_PATH.exists():
        return pd.DataFrame()
    conn = _conn()
    df = pd.read_sql_query("SELECT * FROM metrics", conn)
    conn.close()
    return df


# ---- Streamlit UI ----
st.set_page_config(page_title="Vega Dashboard", layout="wide")
tab1, tab2, tab3 = st.tabs(["📋 Queue & Generator", "📈 Analytics & Retention", "🧠 Self‑Optimizer & Strategy"])

with tab1:
    st.header("Queue & Generator")
    col1, col2 = st.columns([2, 1])
    with col1:
        st.subheader("Topic Queue")
        topics = load_topics()
        for i, t in enumerate(topics):
            st.text(f"{i+1}. {t}")
        new = st.text_input("Add new topic (Hinglish, Roman script)")
        if st.button("Add"):
            if new:
                save_topics(topics + [new])
                st.rerun()
    with col2:
        st.subheader("Video Mode")
        mode = st.radio("Mode", ["faceless", "face"], horizontal=True)
        orientation = st.radio("Orientation", ["vertical", "horizontal"], horizontal=True, index=0)
        subtitle_mode = st.radio("Subtitle Mode", ["hinglish", "english", "none"], horizontal=True, index=0)
        remaining = max(0, 3 - VIDEOS_TODAY)
        st.write(f"Videos today: {VIDEOS_TODAY} / 3")
        if VIDEOS_TODAY >= 3:
            st.warning("Daily limit reached (3/3). Publish or wait for the next day.")
        if st.button("🚀 Generate Single Video", disabled=(VIDEOS_TODAY >= 10)):
            # Get next topic from queue
            topics = load_topics()
            if not topics:
                st.error("No topics in queue. Add a topic first.")
                st.stop()
            next_topic = topics[0]
            with st.spinner("Running pipeline: 01→02→02b→03..."):
                proc = subprocess.Popen(
                    [".venv\\Scripts\\python.exe", "src/01_script_gen.py", "--orientation", orientation, "--subtitle-mode", subtitle_mode, "--topic", next_topic],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=str(ROOT)
                )
                out_lines = []
                for line in proc.stdout:
                    out_lines.append(line)
                proc.wait()
                if proc.returncode != 0:
                    st.code("".join(out_lines))
                    st.error("01_script_gen.py failed")
                    st.stop()

            with st.spinner("Running 02_voice_and_subs.py..."):
                proc = subprocess.Popen(
                    [".venv\\Scripts\\python.exe", "src/02_voice_and_subs.py"],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=str(ROOT)
                )
                out_lines = []
                for line in proc.stdout:
                    out_lines.append(line)
                proc.wait()
                if proc.returncode != 0:
                    st.code("".join(out_lines))
                    st.error("02_voice_and_subs.py failed")
                    st.stop()

            with st.spinner("Running 03_render_video.py..."):
                proc = subprocess.Popen(
                    [".venv\\Scripts\\python.exe", "src/03_render_video.py"],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=str(ROOT)
                )
                out_lines = []
                for line in proc.stdout:
                    out_lines.append(line)
                proc.wait()
                if proc.returncode != 0:
                    st.code("".join(out_lines))
                    st.error("03_render_video.py failed")
                    st.stop()

            st.success("Pipeline complete! Check output/ for the final video.")
            st.rerun()
        st.divider()
        st.subheader("Preview Output MP4s")
        mp4s = list(OUTPUT.glob("*.mp4"))
        mp4s.sort(key=lambda f: f.stat().st_mtime, reverse=True)  # newest-first

        show_all = st.checkbox("Show all output MP4s", value=False)

        # Video preview: show latest by default, all when toggled
        if show_all:
            preview_mp4s = mp4s
        else:
            preview_mp4s = [mp4s[0]] if mp4s else []

        for f in preview_mp4s:
            st.video(str(f))

        if mp4s:
            selected = st.selectbox("Select MP4 to publish", mp4s, format_func=lambda p: p.name, key="publish_select")
            pub_console = st.empty()
            if st.button("📤 Publish Selected"):
                with st.spinner("Publishing…"):
                    proc = subprocess.Popen([".venv\\Scripts\\python.exe", "src/04_publish.py", "--all", str(selected)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=str(ROOT))
                    out_lines = []
                    for line in proc.stdout:
                        out_lines.append(line)
                        pub_console.code("".join(out_lines))
                    proc.wait()
                if proc.returncode == 0:
                    st.success("Publish complete.")
                else:
                    st.error("Publish failed.")
        else:
            st.info("No MP4 files in output/ yet.")

with tab2:
    st.header("Analytics & Retention")
    colm1, colm2 = st.columns([3, 1])
    with colm2:
        if st.button("🔄 Fetch Metrics (05_fetch_metrics.py)"):
            with st.spinner("Fetching metrics…"):
                res = subprocess.run([".venv\\Scripts\\python.exe", "src/05_fetch_metrics.py"],
                                     capture_output=True, text=True, cwd=str(ROOT))
            st.code(res.stdout)
            if res.stderr:
                st.error(res.stderr)
            st.rerun()
    dfm = load_metrics()
    if dfm.empty:
        st.info("No metrics yet – run 05_fetch_metrics.py after publishing.")
    else:
        st.subheader("Recent Metrics (24h / 72h)")
        st.dataframe(dfm.tail(20), use_container_width=True)
        for platform in dfm["platform"].unique():
            sub = dfm[dfm["platform"] == platform]
            fig = px.line(sub, x="hours_since_post", y="retention_pct",
                          color="video_id", title=f"{platform} retention")
            st.plotly_chart(fig, use_container_width=True)
            fig2 = px.bar(sub, x="hours_since_post", y="score",
                          title=f"{platform} score")
            st.plotly_chart(fig2, use_container_width=True)

with tab3:
    st.header("Self‑Optimizer & Strategy")
    st.subheader("Current strategy.json")
    st.json(load_strategy())
    if st.button("🔧 Run Optimizer (06_optimize.py)"):
        with st.spinner("Calling optimizer…"):
            res = subprocess.run([".venv\\Scripts\\python.exe", "src/06_optimize.py"],
                                 capture_output=True, text=True)
        st.text(res.stdout)
        if res.stderr:
            st.error(res.stderr)
    st.divider()
    st.subheader("Recent Optimizer Logs")
    # Could read a log file; placeholder
    st.info("Log file not implemented yet.")



