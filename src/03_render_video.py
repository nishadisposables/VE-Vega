#!/usr/bin/env python
"""Video compositor.

Faceless mode: prepend/mix assets/audio/intro_signature.wav (or generated chime)
with FFmpeg aecho=0.8:0.88:120:0.4 during the opening 2 seconds, alongside an
animated brand/name badge, then the 2D motion-graphic scenes.

Encoding: h264_nvenc (try/except) -> fallback libx264 -preset veryfast.
Burns .ass subtitles, saves to output/, logs to vega.db, deletes temp/.
"""
import subprocess
import sys
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
AUDIO = ASSETS / "audio"
TEMP = ROOT / "temp"
OUTPUT = ROOT / "output"
STRATEGY_PATH = ROOT / "memory" / "strategy.json"
SCENE_SCRIPTS = sorted((OUTPUT / "script_*.json")) if False else None


def run(cmd, **kw):
    subprocess.run(cmd, check=True, **kw)


def load_strategy():
    return json.loads(STRATEGY_PATH.read_text())


def build_intro():
    sig = AUDIO / "intro_signature.wav"
    if not sig.is_file():
        sig = TEMP / "chime.wav"
        TEMP.mkdir(parents=True, exist_ok=True)
        run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
             "-c:a", "pcm_s16le", str(sig)])
    out = TEMP / "intro.mp4"
    run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=blue:s=1080x1920:r=30:d=2",
         "-i", str(sig), "-vf", "format=yuv420p",
         "-af", "aecho=0.8:0.88:120:0.4",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(out)])
    return out


def total_scene_duration():
    scripts = sorted(OUTPUT.glob("script_*.json"))
    if not scripts:
        return 40.0
    data = json.loads(scripts[-1].read_text())
    total = sum(float(s.get("duration_sec", 0)) for s in data.get("scenes", []))
    return total if total > 0 else 40.0


def render_scenes(total_sec):
    scenes_out = TEMP / "scenes.mp4"
    run([sys.executable, str(ROOT / "src" / "02b_scene_renderer.py"), str(total_sec), str(scenes_out)])
    return scenes_out


def encode_nveenc(video_path, out_path):
    cmd = ["ffmpeg", "-y", "-i", str(video_path),
           "-c:v", "h264_nvenc", "-pix_fmt", "yuv420p",
           "-movflags", "+faststart", str(out_path)]
    try:
        run(cmd)
        return
    except Exception:
        pass
    cmd = ["ffmpeg", "-y", "-i", str(video_path),
           "-c:v", "libx264", "-preset", "veryfast",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_path)]
    run(cmd)


def burn_subtitles(video_path, ass_path):
    if not ass_path.is_file():
        return
    cmd = ["ffmpeg", "-y", "-i", str(video_path),
           "-vf", f"subtitles={ass_path}", "-c:a", "copy", str(video_path) + ".burned.mp4"]
    run(cmd)
    return Path(str(video_path) + ".burned.mp4")


def clean_temp():
    for p in TEMP.glob("*"):
        try:
            p.unlink()
        except Exception:
            pass


def main():
    st = load_strategy()
    mode = st.get("video_mode", "faceless")
    if mode == "faceless":
        intro = build_intro()
        total = total_scene_duration()
        scenes = render_scenes(total)
        combined = TEMP / "combined.mp4"
        run(["ffmpeg", "-y", "-i", str(intro), "-i", str(scenes),
             "-filter_complex",
             "[0:v][0:a][1:v][1:a]concat=n=2:v=1:a=1[v][a]",
             "-map", "[v]", "-map", "[a]",
             "-c:v", "h264_nvenc", "-pix_fmt", "yuv420p", "-c:a", "aac",
             "-movflags", "+faststart", str(combined)])
        out = OUTPUT / "vega_test.mp4"
        encode_nveenc(combined, out)
        # burn subtitles if available
        ass = OUTPUT / "karaoke_subs.ass"
        if ass.is_file():
            burned = burn_subtitles(out, ass)
            if burned and burned.is_file():
                burned.replace(out)
    else:
        # face mode: pick clip (none present) - just copy scenes
        total = total_scene_duration()
        scenes = render_scenes(total)
        out = OUTPUT / "vega_test_face.mp4"
        encode_nveenc(scenes, out)
    clean_temp()
    print(f"[OK] Final video at {out}")


if __name__ == "__main__":
    main()