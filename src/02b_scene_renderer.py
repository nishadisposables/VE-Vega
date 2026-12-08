#!/usr/bin/env python
"""Local 2D motion-graphic renderer: Pillow + numpy (matplotlib optional).
Renders 1080x1920 @30fps frames with moving grid, bottom progress bar,
and a 2-second animated brand/name intro badge.
Frames are raw RGBA piped to FFmpeg stdin (no PNGs on disk).
"""
import subprocess
import sys
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
FPS = 30
FONT_PATH = Path(__file__).resolve().parents[1] / "assets" / "fonts" / "VegaBold.ttf"


def load_latest_script():
    root = Path(__file__).resolve().parents[1]
    scripts = sorted(root.glob("output/script_*.json"))
    if not scripts:
        return None
    with open(scripts[-1], "r", encoding="utf-8") as f:
        return json.load(f)


def ease_out_cubic(u: float) -> float:
    return 1 - (1 - u) ** 3


def snap_in(u: float) -> float:
    return u ** 1.6


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int):
    """Return list of lines so each line fits within max_w."""
    words = text.split()
    lines = []
    cur = ""
    for w in words:
        test = (cur + " " + w).strip()
        if draw.textlength(test, font=font) <= max_w:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def draw_background(draw: ImageDraw.ImageDraw, t: float, total: float):
    """Persistent animated grid + subtle radial glow sweep that stays alive."""
    step = 80
    offset = int(t * 1.5) % step
    # vertical grid lines
    for x in range(0, W, step):
        draw.line([(x + offset, 0), (x + offset, H)], fill=(0, 120, 255, 60), width=1)
    # horizontal grid lines
    for y in range(0, H, step):
        draw.line([(0, y + offset), (W, y + offset)], fill=(0, 120, 255, 60), width=1)

    # vertical glow sweep across full height
    sweep_y = (t * 0.10) % 1.0
    sweep_px = int(sweep_y * H)
    for yy in range(max(0, sweep_px - 140), min(H, sweep_px + 140)):
        alpha = int(20 * (1 - abs(yy - sweep_px) / 140))
        if alpha > 0:
            draw.line([(0, yy), (W, yy)], fill=(255, 180, 0, alpha), width=1)


def make_frame(t, total, script=None):
    img = Image.new("RGBA", (W, H), (10, 12, 20, 255))
    draw = ImageDraw.Draw(img)
    draw_background(draw, t, total)
    # bottom progress bar
    p = min(max(t / total, 0.0), 1.0)
    bar_h = int(20 * p)
    draw.rectangle([0, H - 20, W, H - 20 + bar_h], fill=(255, 255, 255, 180))
    # 2-second animated brand badge intro (draw "Vega" only once)
    if t <= 2.0:
        cx, cy = W // 2, H // 2
        r = int(80 + 20 * np.sin(t * 4))
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 200, 0, 255), width=4)
        try:
            font = ImageFont.truetype(str(FONT_PATH), 48)
            draw.text((cx - 50, cy - 30), "Vega", fill=(255, 200, 0, 255), font=font)
        except Exception:
            draw.text((cx - 50, cy - 30), "Vega", fill=(255, 200, 0, 255))
    # Draw scene-specific content based on time
    if script and "scenes" in script:
        scene_start = 0.0
        for scene in script["scenes"]:
            dur = float(scene.get("duration_sec", 0))
            scene_end = scene_start + dur
            if scene_start <= t < scene_end:
                scene_rel = t - scene_start
                draw_scene(draw, scene.get("title", ""), scene_rel, dur)
                break
            scene_start = scene_end
    return img


def draw_scene(draw, scene_type, t, dur):
    cx, cy = W // 2, H // 2
    try:
        font_lg = ImageFont.truetype(str(FONT_PATH), 72)
        font_md = ImageFont.truetype(str(FONT_PATH), 48)
        font_sm = ImageFont.truetype(str(FONT_PATH), 36)
    except Exception:
        font_lg = font_md = font_sm = ImageFont.load_default()

    if scene_type == "hook_card":
        card_h = 400
        card_y = cy - card_h // 2
        draw.rounded_rectangle([80, card_y, W - 80, card_y + card_h],
                               radius=20, fill=(30, 35, 50, 230), outline=(0, 120, 255, 255), width=3)
        draw.text((cx, card_y + 60), "HOOK CARD", fill=(255, 255, 255, 255), font=font_lg, anchor="mm")
        draw.text((cx, card_y + 160), "Attention-grabbing opener", fill=(200, 220, 255, 255), font=font_md, anchor="mm")
        pulse = int(10 + 15 * abs(np.sin(t * 3)))
        draw.ellipse([cx - pulse, cy + 50 - pulse, cx + pulse, cy + 50 + pulse],
                     outline=(255, 200, 0, 180), width=3)

    elif scene_type == "stat_counter":
        val = int(1000 + 9000 * min(t / dur, 1.0))
        draw.text((cx, cy - 100), "STAT COUNTER", fill=(0, 180, 255, 255), font=font_md, anchor="mm")
        draw.text((cx, cy + 20), f"{val:,}", fill=(255, 255, 255, 255), font=font_lg, anchor="mm")
        bar_w = int(600 * min(t / dur, 1.0))
        draw.rectangle([cx - 300, cy + 120, cx - 300 + bar_w, cy + 140], fill=(0, 200, 100, 200))
        draw.rectangle([cx - 300, cy + 120, cx + 300, cy + 140], outline=(255, 255, 255, 100), width=2)

    elif scene_type == "bar_chart":
        draw.text((cx, 200), "BAR CHART", fill=(0, 180, 255, 255), font=font_md, anchor="mm")
        labels = ["AI Tools", "Business", "Productivity", "Content", "Growth"]
        values = [0.85, 0.62, 0.74, 0.91, 0.68]
        bar_max_w = 700
        start_y = 320
        for i, (label, val) in enumerate(zip(labels, values)):
            y = start_y + i * 130
            draw.text((100, y + 15), label, fill=(255, 255, 255, 255), font=font_sm, anchor="lm")
            draw.rounded_rectangle([280, y, 280 + bar_max_w, y + 40], radius=10, fill=(30, 35, 50, 200))
            fill_w = int(bar_max_w * val * min(t / dur, 1.0))
            color = (0, int(150 + 100 * min(t / dur, 1.0)), 255, 255)
            draw.rounded_rectangle([280, y, 280 + fill_w, y + 40], radius=10, fill=color)
            draw.text((W - 100, y + 15), f"{int(val*100)}%", fill=(255, 200, 0, 255), font=font_sm, anchor="rm")

    elif scene_type == "comparison_split":
        draw.text((cx, 180), "COMPARISON SPLIT", fill=(0, 180, 255, 255), font=font_md, anchor="mm")
        panel_w = cx - 100
        panel_h = 600
        draw.rounded_rectangle([80, 260, 80 + panel_w, 260 + panel_h], radius=15,
                               fill=(20, 40, 30, 220), outline=(0, 200, 100, 255), width=2)
        draw.rounded_rectangle([cx + 20, 260, cx + 20 + panel_w, 260 + panel_h], radius=15,
                               fill=(40, 20, 30, 220), outline=(255, 100, 100, 255), width=2)
        draw.text((80 + panel_w // 2, 320), "BEFORE", fill=(0, 255, 150, 255), font=font_lg, anchor="mm")
        draw.text((cx + 20 + panel_w // 2, 320), "AFTER", fill=(255, 150, 150, 255), font=font_lg, anchor="mm")
        draw.text((80 + panel_w // 2, 450), "2.3 hrs/day", fill=(255, 255, 255, 200), font=font_md, anchor="mm")
        draw.text((cx + 20 + panel_w // 2, 450), "47 min/day", fill=(255, 255, 255, 200), font=font_md, anchor="mm")

    elif scene_type == "step_flow":
        draw.text((cx, 150), "STEP FLOW", fill=(0, 180, 255, 255), font=font_md, anchor="mm")
        steps = ["Collect", "Process", "Analyze", "Generate", "Publish"]
        step_count = len(steps)
        step_w = min(180, (W - 100) // step_count)
        start_x = (W - step_count * step_w) // 2
        for i, step in enumerate(steps):
            x = start_x + i * step_w
            y = 300
            r = 50
            color = (0, 180, 255, 255) if i <= int(t / dur * step_count) else (80, 80, 80, 150)
            draw.ellipse([x, y - r, x + 2*r, y + r], fill=color)
            draw.text((x + r, y - 5), str(i+1), fill=(255, 255, 255, 255), font=font_lg, anchor="mm")
            draw.text((x + r, y + r + 40), step, fill=(255, 255, 255, 255), font=font_sm, anchor="mm")
            if i < step_count - 1:
                ax = x + 2*r
                draw.line([ax, y, ax + step_w - 2*r, y], fill=(0, 180, 255, 180), width=4)
                draw.polygon([(ax + step_w - 2*r, y), (ax + step_w - 2*r - 15, y - 10), (ax + step_w - 2*r - 15, y + 10)],
                             fill=(0, 180, 255, 180))


def main():
    total = float(sys.argv[1]) if len(sys.argv) > 1 else 5.0
    root = Path(__file__).resolve().parents[1]
    out = sys.argv[2] if len(sys.argv) > 2 else str(root / "temp" / "frames.mp4")
    script = load_latest_script()
    cmd = ["ffmpeg", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-y", "-an", "-c:v", "h264_nvenc",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    n_frames = int(total * FPS)
    for i in range(n_frames):
        frame = make_frame(i / FPS, total, script)
        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        cmd2 = ["ffmpeg", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}",
                "-r", str(FPS), "-i", "-", "-y", "-an", "-c:v", "libx264",
                "-preset", "veryfast", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out]
        proc = subprocess.Popen(cmd2, stdin=subprocess.PIPE)
        for i in range(n_frames):
            frame = make_frame(i / FPS, total, script)
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        proc.wait()
    print(f"[OK] Rendered {n_frames} frames -> {out}")


if __name__ == "__main__":
    main()