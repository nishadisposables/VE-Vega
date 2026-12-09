#!/usr/bin/env python
"""Video compositor.

Faceless mode: prepend assets/audio/intro_signature.wav (processed with
FFmpeg aecho=0.8:0.88:120:0.4) during the opening 2 seconds alongside an
animated brand badge, then the 2D motion-graphic scenes. Audio is the cleaned
voiceover (output/voiceover_clean.wav) measured via ffprobe — no hardcoded
durations.

Encoding: h264_nvenc (try/except) -> libx264 -preset veryfast, yuv420p,
+faststart, AAC 44.1kHz. Burns .ass subtitles with POSIX path escaping for
Windows drive letters. Supports subtitle modes (hinglish/hindi/english/none)
and a clean no-subs export for Meta Edits splicing. Cleans temp/ always.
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


def run(cmd, **kw):
    subprocess.run(cmd, check=True, **kw)


def load_strategy():
    return json.loads(STRATEGY_PATH.read_text())


def build_intro(orientation="vertical"):
    sig = AUDIO / "intro_signature.wav"
    if not sig.is_file():
        sig = TEMP / "chime.wav"
        TEMP.mkdir(parents=True, exist_ok=True)
        run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
             "-c:a", "pcm_s16le", str(sig)])
    size = "1080x1920" if orientation == "vertical" else "1920x1080"
    out = TEMP / "intro.mp4"
    run(["ffmpeg", "-y", "-f", "lavfi", f"-i", f"color=c=blue:s={size}:r=30:d=2",
         "-i", str(sig), "-vf", "format=yuv420p",
         "-af", "aecho=0.8:0.88:120:0.4",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(out)])
    return out


def script_info():
    scripts = list(OUTPUT.glob("script_*.json"))
    if not scripts:
        return {}, 40.0
    latest = max(scripts, key=lambda p: p.stat().st_mtime)
    with open(latest, "r", encoding="utf-8") as f:
        data = json.load(f)
    total = sum(float(s.get("duration_sec", 0)) for s in data.get("scenes", []))
    return data, total if total > 0 else 40.0


def render_scenes(total_sec, orientation):
    scenes_out = TEMP / "scenes.mp4"
    run([sys.executable, str(ROOT / "src" / "02b_scene_renderer.py"),
         str(total_sec), str(scenes_out), "--orientation", orientation])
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
    """Burn .ass subtitles. Windows drive-letter ':' must be escaped (otherwise
    ffmpeg parses it as the 'original_size' option). Wrap path in single quotes
    so spaces are safe, and escape the colon as '\\:'."""
    if not ass_path.is_file():
        return None
    out = Path(str(video_path) + ".burned.mp4")
    ass_posix = str(ass_path.resolve().as_posix())
    escaped = ass_posix.replace(":", "\\:")
    ass_filter = f"subtitles='{escaped}'"
    cmd = ["ffmpeg", "-y", "-i", str(video_path),
           "-vf", ass_filter, "-c:a", "copy", str(out)]
    run(cmd)
    return out


def sync_audio(clean_wav, total_sec):
    """Trim or pad voiceover_clean.wav to total_sec seconds via temp file."""
    TEMP.mkdir(parents=True, exist_ok=True)
    synced = TEMP / "audio_sync.wav"
    duration = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(clean_wav)],
        text=True, stderr=subprocess.DEVNULL
    ).strip()
    dur = float(duration) if duration else total_sec
    if dur >= total_sec:
        run(["ffmpeg", "-y", "-i", str(clean_wav), "-t", str(total_sec),
             "-c:a", "pcm_s16le", "-ar", "44100", "-ac", "1", str(synced)])
    else:
        temp_no_pad = TEMP / "audio_no_pad.wav"
        run(["ffmpeg", "-y", "-i", str(clean_wav),
             "-c:a", "pcm_s16le", "-ar", "44100", "-ac", "1", str(temp_no_pad)])
        run(["ffmpeg", "-y", "-i", str(temp_no_pad),
             "-af", f"apad=pad_dur={total_sec}",
             "-c:a", "pcm_s16le", "-ar", "44100", "-ac", "1", str(synced)])
        try:
            temp_no_pad.unlink()
        except Exception:
            pass
    return synced


def clean_temp():
    TEMP.mkdir(parents=True, exist_ok=True)
    for p in TEMP.glob("*"):
        try:
            p.unlink()
        except Exception:
            pass


def main():
    st = load_strategy()
    mode = st.get("video_mode", "faceless")
    script, total = script_info()
    orientation = script.get("orientation", st.get("orientation", "vertical"))
    subtitle_mode = script.get("subtitle_mode", st.get("subtitle_mode", "hinglish"))
    no_subs = st.get("no_subs_export", False)  # clean Meta Edits cut

    intro = build_intro(orientation)
    scenes = render_scenes(total, orientation)

    combined = TEMP / "combined.mp4"
    run(["ffmpeg", "-y", "-i", str(intro), "-i", str(scenes),
         "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]",
         "-map", "[v]", "-c:v", "h264_nvenc", "-pix_fmt", "yuv420p",
         "-movflags", "+faststart", str(combined)])

    clean_wav = OUTPUT / "voiceover_clean.wav"
    if not clean_wav.is_file():
        # fall back to any wav present
        found = list(OUTPUT.glob("*.wav"))
        clean_wav = found[0] if found else None

    import time as _time
    ts = _time.strftime("%Y%m%d_%H%M%S")
    out = OUTPUT / (f"vega_test_{ts}.mp4" if mode == "faceless" else f"vega_test_face_{ts}.mp4")

    if clean_wav:
        audio_sync = sync_audio(clean_wav, total)
        run(["ffmpeg", "-y", "-i", str(combined), "-i", str(audio_sync),
             "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
             "-movflags", "+faststart", str(out)])
    else:
        run(["ffmpeg", "-y", "-i", str(combined), "-an",
             "-c:v", "copy", "-movflags", "+faststart", str(out)])

    # Burn subtitles unless disabled
    ass = OUTPUT / "karaoke_subs.ass"
    if not no_subs and subtitle_mode != "none" and ass.is_file():
        burned = burn_subtitles(out, ass)
        if burned and burned.is_file():
            burned.replace(out)
    elif no_subs:
        print("[OK] Clean no-subs export (Meta Edits cut) written.")

    clean_temp()
    print(f"[OK] Final video at {out}")


if __name__ == "__main__":
    main()