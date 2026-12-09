#!/usr/bin/env python
"""Horizontal-to-vertical clip cutter with focus (src/02c_refocus_crop.py).

Takes a horizontal source video (1920x1080 or wider) and optional start/end
timestamps + focus tracking (focus_mode: center, left, right, subject_motion,
or manual focus_x in 0.0-1.0). Computes a smoothed, damped horizontal crop
window (ease_out_cubic / velocity-clamped pan) and crops/scales to
1080x1920 @ 30fps via FFmpeg rawvideo pipe (Pillow only, no OpenCV).
"""
import subprocess
import sys
import math
import argparse
from pathlib import Path
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]

OUT_W, OUT_H = 1080, 1920
FPS = 30


def get_video_info(path):
    """Return dict with width, height, duration via ffprobe."""
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate:format=duration",
         "-of", "json", str(path)],
        text=True, stderr=subprocess.DEVNULL
    )
    import json
    data = json.loads(out)
    streams = data.get("streams", [])
    if not streams:
        raise RuntimeError(f"No video stream in {path}")
    s = streams[0]
    dur = data.get("format", {}).get("duration")
    fps_raw = s.get("r_frame_rate", "30")
    fps = float(fps_raw.split("/")[0]) if "/" in fps_raw else float(fps_raw)
    return {
        "w": int(s["width"]),
        "h": int(s["height"]),
        "fps": fps,
        "duration": float(dur) if dur else None,
    }


def ease_out_cubic(u: float) -> float:
    return 1 - (1 - u) ** 3


def decode_cmd(input_path, start=0.0, duration=None):
    cmd = ["ffmpeg", "-v", "error"]
    if start and start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(input_path)]
    if duration and duration > 0:
        cmd += ["-t", f"{duration:.3f}"]
    cmd += ["-f", "rawvideo", "-pix_fmt", "rgb24",
            "-vf", "format=rgb24", "-"]
    return cmd


def encode_cmd(out_path):
    return [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{OUT_W}x{OUT_H}",
        "-r", str(FPS), "-i", "-",
        "-an",
        "-c:v", "h264_nvenc", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(out_path),
    ]


def main():
    import argparse, json, math
    parser = argparse.ArgumentParser(description="Horizontal->vertical focus crop")
    parser.add_argument("input", help="horizontal source video path")
    parser.add_argument("--start", type=float, default=None, help="start timestamp (seconds)")
    parser.add_argument("--end", type=float, default=None, help="end timestamp (seconds)")
    parser.add_argument("--focus", default="subject_motion",
                        choices=["center", "left", "right", "subject_motion"])
    parser.add_argument("--focus-x", type=float, default=None, help="manual focus_x in [0,1]")
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    info = get_video_info(args.input)
    W, H = info["w"], info["h"]
    cw = max(1, int(W * 0.8))
    ch = max(1, int(cw * H / W))
    x_start = int(round(0.5 * (W - cw)))
    if args.focus == "left":
        static_focus_x = 0.25
        x_target = int(round(static_focus_x * (W - cw)))
    elif args.focus == "right":
        static_focus_x = 0.75
        x_target = int(round(static_focus_x * (W - cw)))
    elif args.focus == "center":
        static_focus_x = 0.5
        x_target = int(round(static_focus_x * (W - cw)))
    elif args.focus == "subject_motion":
        static_focus_x = None
        x_target = x_start
    else:
        static_focus_x = None
        x_target = x_start
    if args.focus_x is not None:
        static_focus_x = max(0.0, min(1.0, args.focus_x))
        x_target = int(round(static_focus_x * (W - cw)))
    start = args.start if args.start is not None else 0.0
    end = args.end if args.end is not None else (info["duration"] or 0.0)
    if end <= start:
        end = start + 1.0
    out_path = Path(args.out) if args.out else ROOT / "temp" / (Path(args.input).stem + "_refocused.mp4")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    dec = subprocess.Popen(decode_cmd(args.input, start=start, duration=end-start), stdout=subprocess.PIPE)
    enc = subprocess.Popen(encode_cmd(str(out_path)), stdin=subprocess.PIPE)

    n_frames = int(math.floor((end - start) * FPS)) + 1
    total_sec = end - start
    cur_x = float(x_start)
    alpha = 0.15  # damping for damped pan

    for i in range(n_frames):
        t = start + i / FPS
        raw = b""
        frame_size = W * H * 3
        while len(raw) < frame_size:
            chunk = dec.stdout.read(frame_size - len(raw))
            if not chunk:
                break
            raw += chunk
        if len(raw) < frame_size:
            break
        img = Image.frombytes("RGB", (W, H), raw[:frame_size])
        if args.focus == "subject_motion" and static_focus_x is None:
            # compute saliency from current frame
            arr = np.frombuffer(raw, dtype=np.uint8).reshape((H, W, 3))
            luma = arr.mean(axis=2).astype(np.float32)
            gx = np.roll(luma, -1, axis=1) - np.roll(luma, 1, axis=1)
            gx[:, 0] = 0; gx[:, -1] = 0
            gy = np.roll(luma, -1, axis=0) - np.roll(luma, 1, axis=0)
            gy[0, :] = 0; gy[-1, :] = 0
            edge = np.hypot(gx, gy)
            sal = luma * edge
            y, x = np.unravel_index(np.argmax(sal), sal.shape)
            target_x = float(x) / W  # already normalized 0-1
            # exponential smoothing toward current frame's saliency center
            cur_x = cur_x + alpha * (target_x * (W - cw) - cur_x)
            x = int(round(cur_x))
        else:
            # fixed-focus modes (center/left/right) via ease_out_cubic pan
            p = (t - start) / total_sec if total_sec > 0 else 0
            p = min(max(p, 0.0), 1.0)
            x = int(round(x_start + (x_target - x_start) * ease_out_cubic(p)))
        x = max(0, min(W - cw, x))  # clamp to valid crop range
        img_crop = img.crop((x, 0, x + cw, ch))
        out_img = img_crop.resize((OUT_W, OUT_H), Image.LANCZOS)
        rgba = out_img.convert("RGBA")
        enc.stdin.write(rgba.tobytes())
    enc.stdin.close()
    enc.wait()
    dec.stdout.close()
    dec.wait()
    print(f"[OK] Refocused video written to {out_path}")


if __name__ == "__main__":
    main()
