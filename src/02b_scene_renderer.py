#!/usr/bin/env python
"""Local 2D motion-graphic renderer: Pillow + numpy (matplotlib optional).
Renders 1080x1920 or 1920x1080 @30fps frames with themed gradients,
grid, vignette, animated cards, and beat-paced entrance/ambient/exit.
Frames are raw RGBA piped to FFmpeg stdin (no PNGs on disk).
"""
import subprocess
import sys
import json
import math
import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    MATPLOTLIB_AVAILABLE = True
except Exception:
    MATPLOTLIB_AVAILABLE = False

VALID_ORIENTATION = ("vertical", "horizontal")
CANVAS = {
    "vertical": (1080, 1920),
    "horizontal": (1920, 1080),
}
FPS = 30
ROOT = Path(__file__).resolve().parents[1]
BEAT_MIN = 1.5
BEAT_MAX = 2.5
FONT_PATH = Path(__file__).resolve().parents[1] / "assets" / "fonts" / "VegaBold.ttf"


def load_latest_script():
    root = Path(__file__).resolve().parents[1]
    scripts = list(root.glob("output/script_*.json"))
    if not scripts:
        return None
    latest = max(scripts, key=lambda p: p.stat().st_mtime)
    with open(latest, "r", encoding="utf-8") as f:
        return json.load(f)


def clamp01(u: float) -> float:
    return max(0.0, min(1.0, u))


def ease_out_cubic(u: float) -> float:
    u = clamp01(u)
    return 1.0 - (1.0 - u) ** 3


def ease_in_out_cubic(u: float) -> float:
    u = clamp01(u)
    return 4 * u ** 3 if u < 0.5 else 1.0 - (1.0 - 2 * u) ** 3 / 2.0


def ease_out_back(u: float) -> float:
    u = clamp01(u)
    c1 = 1.70158 * 1.525
    c2 = c1 + 1.0
    return c1 * u ** 3 - c2 * u ** 2 + u


def bounce_settle(u: float) -> float:
    return u * 1.2 - 0.2 * u ** 2


def wrap_text(draw, text, font, max_w):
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


THEME_PALETTE = {
    "electric_cyber": {"primary": "#0A0A12", "secondary": "#00F2FF", "accent": "#FF00CC"},
    "sunset_coral":   {"primary": "#140B1A", "secondary": "#FF6B6B", "accent": "#FFE66D"},
    "emerald_neon":   {"primary": "#061A14", "secondary": "#00FF88", "accent": "#00C860"},
    "gold_obsidian":  {"primary": "#0D0D11", "secondary": "#FFD700", "accent": "#FF8C00"},
    "mint_slate":     {"primary": "#0B1626", "secondary": "#7DF9FF", "accent": "#00B4FF"},
}


def pick_theme(scene, scene_index):
    acc = scene.get("accent_color", "").lstrip("#").lower()
    for name, pal in THEME_PALETTE.items():
        if pal["accent"].lstrip("#").lower() == acc or pal["secondary"].lstrip("#").lower() == acc:
            return name
    beat = scene.get("beat_type", "")
    mapping = {"callout": "electric_cyber", "stat_pop": "emerald_neon",
               "chart_anim": "emerald_neon", "split_compare": "sunset_coral",
               "flow_steps": "gold_obsidian", "broll_cutaway": "mint_slate"}
    if beat in mapping:
        return mapping[beat]
    return list(THEME_PALETTE.keys())[scene_index % len(THEME_PALETTE)]

def pre_cache_layers(W, H, theme_name=None):
    """Pre-cache reusable surfaces so the per-frame loop stays fast (no disk PNGs)."""
    layers = {}
    pal = THEME_PALETTE.get(theme_name or "electric_cyber")
    prim = pal["primary"] if pal else "#0A0A12"
    sec = pal["secondary"] if pal else "#00F2FF"
    acc = pal["accent"] if pal else "#00F2FF"

    p1 = int(prim[1:3], 16); p2 = int(prim[3:5], 16); p3 = int(prim[5:7], 16)
    s1 = int(sec[1:3], 16); s2 = int(sec[3:5], 16); s3 = int(sec[5:7], 16)
    a1 = int(acc[1:3], 16); a2 = int(acc[3:5], 16); a3 = int(acc[5:7], 16)

    # gradient background
    bg = Image.new("RGBA", (W, H), (10, 12, 20, 255))
    d = ImageDraw.Draw(bg)
    for yy in range(H):
        frac = yy / H
        col = int(p1 * (1 - frac) + s1 * frac)
        col2 = int(p2 * (1 - frac) + s2 * frac)
        col3 = int(p3 * (1 - frac) + s3 * frac)
        d.line([(0, yy), (W, yy)], fill=(col, col2, col3, 255))
    layers["bg"] = bg

    # grid overlay
    grid = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    step = max(60, int(min(W, H) * 0.06))
    for x in range(0, W, step):
        gd.line([(x, 0), (x, H)], fill=(a1, a2, a3, 20), width=1)
    for y in range(0, H, step):
        gd.line([(0, y), (W, y)], fill=(a1, a2, a3, 20), width=1)
    layers["grid"] = grid

    # vignette
    vig = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    vd = ImageDraw.Draw(vig)
    cx, cy = W // 2, H // 2
    rmax = math.hypot(W, H)
    for r in range(0, int(rmax), 40):
        alpha = int(45 * (r / rmax)) if r > 0 else 0
        vd.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(0, 0, 0, alpha), width=1)
    layers["vignette"] = vig

    # drop-shadow card mask (blurred rounded rect alpha)
    mask_w = max(400, int(W * 0.6))
    mask_h = max(300, int(H * 0.4))
    mask = Image.new("L", (mask_w, mask_h), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0, 0, mask_w - 1, mask_h - 1], radius=24, fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(radius=24))
    layers["shadow_mask"] = mask

    # accent bar strip
    bar = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bar)
    bw = max(60, int(W * 0.06))
    for x in range(0, W, bw * 3):
        bd.line([(x, 0), (x, H)], fill=(a1, a2, a3, 40), width=max(2, bw // 4))
    layers["accent_bar"] = bar

    # pill tag template (rounded rect, secondary bg)
    pill = Image.new("RGBA", (220, 60), (0, 0, 0, 0))
    pd = ImageDraw.Draw(pill)
    pd.rounded_rectangle([0, 0, 219, 59], radius=14, fill=(s1, s2, s3, 230))
    layers["pill_tag"] = pill

    # matplotlib sparkline surface (cached)
    spark = Image.new("RGBA", (W, int(H * 0.22)), (0, 0, 0, 0))
    if MATPLOTLIB_AVAILABLE:
        fig, ax = plt.subplots(figsize=(W / 100, int(H * 0.22) / 100), dpi=100)
        fig.patch.set_alpha(0)
        ax.axis("off")
        xs = list(range(30))
        ys = [math.sin(i * 0.5) * 0.5 + 0.5 for i in xs]
        ax.plot(xs, ys, color=acc, linewidth=3, alpha=0.9)
        ax.fill_between(xs, ys, 0, color=acc, alpha=0.25)
        fig.canvas.draw()
        buf = fig.canvas.buffer_rgba()
        spark = Image.frombuffer("RGBA", fig.canvas.get_width_height(), buf, "raw", "RGBA", 0, 1)
        plt.close(fig)
    layers["sparkline"] = spark

    return layers


def draw_layered_background(img, t):
    draw = ImageDraw.Draw(img)
    step = 90
    offset = int(t * 1.5) % step
    for x in range(0, img.width, step):
        draw.line([(x + offset, 0), (x + offset, img.height)], fill=(0, 120, 255, 50), width=1)
    for y in range(0, img.height, step):
        draw.line([(0, y + offset), (img.width, y + offset)], fill=(0, 120, 255, 50), width=1)
    sweep = int((t * 0.10) % 1.0 * img.height)
    for yy in range(max(0, sweep - 140), min(img.height, sweep + 140)):
        alpha = int(20 * (1 - abs(yy - sweep) / 140))
        if alpha > 0:
            draw.line([(0, yy), (img.width, yy)], fill=(255, 180, 0, alpha), width=1)


def draw_brand_badge(draw, W, H, t):
    if t > 2.0:
        return
    cx, cy = W // 2, H // 2
    r = int(80 + 20 * np.sin(t * 4))
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 200, 0, 255), width=4)
    try:
        font = ImageFont.truetype(str(FONT_PATH), 48)
        draw.text((cx - 50, cy - 30), "Vega", fill=(255, 200, 0, 255), font=font)
    except Exception:
        draw.text((cx - 50, cy - 30), "Vega", fill=(255, 200, 0, 255))


def fonts_for(W, H):
    base = max(24, int(min(W, H) * 0.03))
    try:
        f_lg = ImageFont.truetype(str(FONT_PATH), base + 24)
        f_md = ImageFont.truetype(str(FONT_PATH), base + 10)
        f_sm = ImageFont.truetype(str(FONT_PATH), base)
    except Exception:
        f_lg = f_md = f_sm = ImageFont.load_default()
    return f_lg, f_md, f_sm


def drop_shadow_card(img, draw, rect, theme_color, fill=(30, 35, 50, 230), shadow_blur=18):
    """Draw card with soft drop-shadow: paste blurred mask offset, then card on top."""
    x0, y0, x1, y1 = rect
    card_w = x1 - x0
    card_h = y1 - y0
    shadow = Image.new("L", (card_w + shadow_blur * 2, card_h + shadow_blur * 2), 0)
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle([shadow_blur, shadow_blur, shadow_blur + card_w - 1,
                          shadow_blur + card_h - 1], radius=20, fill=200)
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=shadow_blur))
    img.paste((0, 0, 0, 120), (x0 - shadow_blur, y0 - shadow_blur), shadow)
    draw.rounded_rectangle(rect, radius=20, fill=fill, outline=theme_color, width=3)


def draw_pill(draw, x, y, text, font, theme_color):
    w = max(120, draw.textlength(text, font=font) + 40)
    h = 52
    draw.rounded_rectangle([x, y, x + w, y + h], radius=12, fill=(40, 40, 50, 230))
    draw.text((x + w / 2, y + h / 2), text, fill=(255, 255, 255, 255),
              font=font, anchor="mm")

BEAT_ENTRANCE = 0.35
BEAT_EXIT = 0.20


def scene_beat_info(t_rel, dur):
    """Return (t_sub, sub_dur, phase) where phase in {'entrance','ambient','exit'}."""
    if dur <= 0:
        return 0.0, 0.0, "ambient"
    n_sub = max(1, int(round(dur / 2.0)))
    sub_dur = dur / n_sub
    if sub_dur > BEAT_MAX:
        n_sub += 1
        sub_dur = dur / n_sub
    if sub_dur < BEAT_MIN:
        n_sub -= 1
        sub_dur = dur / n_sub if n_sub > 0 else dur
    t_sub = t_rel - int(t_rel / sub_dur) * sub_dur
    if t_sub < 0:
        t_sub = 0.0
    if t_sub >= sub_dur:
        t_sub = sub_dur - 1e-6
    if t_sub < BEAT_ENTRANCE:
        phase = "entrance"
    elif t_sub > sub_dur - BEAT_EXIT:
        phase = "exit"
    else:
        phase = "ambient"
    return t_sub, sub_dur, phase


def esc(s, default=""):
    if not s:
        return default
    return str(s)


def draw_scene_text(draw, scene, xy, max_w, max_h, font, theme_color, font_size):
    """Draw script-driven text (label/key_phrase/number) with wrapping."""
    lines = []
    text = esc(scene.get("label") or scene.get("key_phrase")) or "VEGA"
    number = scene.get("number")
    if number:
        text = f"{number}. " + text
    for ln in wrap_text(draw, text, font, max_w):
        lines.append(ln)
    if not lines:
        lines = [text]
    total_h = sum(draw.textlength(ln, font=font) * 1.25 for ln in lines)
    if total_h > max_h:
        scale = max_h / max(total_h, 1)
        new_font = ImageFont.truetype(str(FONT_PATH), max(10, int(font_size * scale)))
        for i, ln in enumerate(lines):
            draw.text((xy[0], xy[1] + i * font_size * 1.25), ln,
                      fill=(255, 255, 255, 255), font=new_font)
        return
    for i, ln in enumerate(lines):
        draw.text((xy[0], xy[1] + i * font_size * 1.25), ln,
                  fill=(255, 255, 255, 255), font=font)


def draw_scene(draw, scene, t_rel, dur, W, H, fx=0.5, fy=0.5,
                fonts=None, layers=None, scene_index=0):
    """Dispatch to the renderer matching the scene's beat_type/title."""
    if fonts is None:
        fonts = fonts_for(W, H)
    f_lg, f_md, f_sm = fonts
    t_sub, sub_dur, phase = scene_beat_info(t_rel, dur)
    if dur > 0:
        p = clamp01(t_sub / sub_dur) if sub_dur > 0 else 0.0
    else:
        p = 0.0
    beat = scene.get("beat_type") or scene.get("title", "generic")
    if beat in ("callout", "hook_card"):
        _draw_hook_card(draw, scene, W, H, fx, fy, f_lg, f_md, phase, p, f_sm)
    elif beat in ("stat_pop", "stat_counter"):
        _draw_stat(draw, scene, W, H, fx, fy, f_lg, f_md, phase, p, f_sm)
    elif beat in ("chart_anim", "bar_chart"):
        _draw_chart(draw, scene, W, H, fx, fy, f_lg, f_md, phase, p, f_sm)
    elif beat in ("split_compare", "comparison_split"):
        _draw_split(draw, scene, W, H, fx, fy, f_lg, f_md, phase, p, f_sm)
    elif beat in ("flow_steps", "step_flow"):
        _draw_flow(draw, scene, W, H, fx, fy, f_lg, f_md, phase, p, f_sm)
    elif beat in ("broll_cutaway",):
        _draw_broll(draw, scene, W, H, fx, fy, f_lg, f_md, phase, p, f_sm)
    else:
        draw.text((W // 2, H // 2), scene.get("title", "VEGA"),
                  fill=(200, 220, 255, 255), font=f_md, anchor="mm")

def _draw_hook_card(draw, scene, W, H, fx, fy, f_lg, f_md, phase, p, f_sm):
    cx = W // 2
    cy = H // 2
    slide = (1.0 - ease_out_cubic(p)) * (W // 4)
    card_y = cy - 200
    draw.rounded_rectangle([cx - 350 + slide, card_y, cx + 350 + slide, card_y + 400],
                           radius=20, fill=(30, 35, 50, 230), outline=(0, 120, 255, 255), width=3)
    draw.text((cx + slide, card_y + 60), "HOOK", fill=(255, 255, 255, 255),
              font=f_lg, anchor="mm")
    draw.text((cx + slide, card_y + 150), "Attention-grabbing opener",
              fill=(200, 220, 255, 255), font=f_md, anchor="mm")
    pulse = int(10 + 15 * abs(np.sin(p * 9)))
    draw.ellipse([cx - pulse + slide, cy + 50 - pulse, cx + pulse + slide, cy + 50 + pulse],
                 outline=(255, 200, 0, 180), width=3)


def _draw_stat(draw, scene, W, H, fx, fy, f_lg, f_md, phase, p, f_sm):
    val = int(1000 + 9000 * p)
    draw.text((W // 2, H - 100), "STAT", fill=(0, 180, 255, 255), font=f_md, anchor="mm")
    draw.text((W // 2, H + 30), f"{val:,}", fill=(255, 255, 255, 255), font=f_lg, anchor="mm")
    bar_w = int(500 * p)
    draw.rectangle([W // 2 - bar_w // 2, H + 50, W // 2 + bar_w // 2, H + 70],
                    fill=(0, 200, 100, 200))
    draw.rectangle([W // 2 - 250, H + 50, W // 2 + 250, H + 70], outline=(255, 255, 255, 100), width=2)
    draw.text((W - 60, H + 30), f"{val}%", fill=(255, 200, 0, 255), font=f_sm, anchor="rm")

def _draw_chart(draw, scene, W, H, fx, fy, f_lg, f_md, phase, p, f_sm):
    labels = ["AI Tools", "Business", "Productivity", "Content", "Growth"]
    values = [0.85, 0.62, 0.74, 0.91, 0.68]
    bar_max_w = min(700, int(W * 0.6))
    start_y = int(H * 0.34)
    for i, (label, val) in enumerate(zip(labels, values)):
        y = start_y + i * 130
        if y > H - 80:
            break
        draw.text((60, y + 15), label, fill=(255, 255, 255, 255), font=f_sm, anchor="lm")
        draw.rounded_rectangle([W // 2 - bar_max_w // 2, y, W // 2 + bar_max_w // 2, y + 40],
                               radius=10, fill=(30, 35, 50, 200))
        fill_w = int(bar_max_w * val * bounce_settle(p))
        draw.rounded_rectangle([W // 2 - fill_w // 2, y, W // 2 + fill_w // 2, y + 40],
                                radius=10, fill=(0, int(150 + 100 * p), 255, 255))
        draw.text((W - 60, y + 15), f"{int(val * 100)}%", fill=(255, 200, 0, 255), font=f_sm, anchor="rm")


def _draw_split(draw, scene, W, H, fx, fy, f_lg, f_md, phase, p, f_sm):
    cx = W // 2
    panel_w = cx - 80
    panel_h = min(650, int(H * 0.5))
    gap = 40
    draw.rounded_rectangle([60, 180, 60 + panel_w, 180 + panel_h], radius=15,
                           fill=(20, 40, 30, 220), outline=(0, 200, 100, 255), width=2)
    draw.rounded_rectangle([cx + 20 + gap, 180, cx + 20 + gap + panel_w, 180 + panel_h],
                           radius=15, fill=(40, 20, 30, 220), outline=(255, 100, 100, 255), width=2)
    draw.text((60 + panel_w // 2, 250), "BEFORE", fill=(0, 255, 150, 255), font=f_lg, anchor="mm")
    draw.text((cx + 20 + gap + panel_w // 2, 250), "AFTER", fill=(255, 150, 150, 255), font=f_lg, anchor="mm")
    draw.text((60 + panel_w // 2, 400), "2.3 hrs/day", fill=(255, 255, 255, 200), font=f_md, anchor="mm")
    draw.text((cx + 20 + gap + panel_w // 2, 400), "47 min/day", fill=(255, 255, 255, 200), font=f_md, anchor="mm")


def _draw_flow(draw, scene, W, H, fx, fy, f_lg, f_md, phase, p, f_sm):
    steps = ["Collect", "Process", "Analyze", "Generate", "Publish"]
    step_count = len(steps)
    step_w = min(160, (W - 100) // step_count)
    start_x = (W - step_count * step_w) // 2
    y = int(H * 0.45)
    r = 50
    for i, step in enumerate(steps):
        x = start_x + i * step_w
        active = i <= int(p * step_count)
        color = (0, 180, 255, 255) if active else (80, 80, 80, 150)
        draw.ellipse([x, y - r, x + 2 * r, y + r], fill=color)
        draw.text((x + r, y - 5), str(i + 1), fill=(255, 255, 255, 255), font=f_lg, anchor="mm")
        draw.text((x + r, y + r + 40), step, fill=(255, 255, 255, 255), font=f_sm, anchor="mm")
        if i < step_count - 1:
            ax = x + 2 * r
            draw.line([ax, y, ax + step_w - 2 * r, y], fill=(0, 180, 255, 180), width=4)
            draw.polygon([(ax + step_w - 2 * r, y), (ax + step_w - 2 * r - 15, y - 10),
                          (ax + step_w - 2 * r - 15, y + 10)], fill=(0, 180, 255, 180))


def _draw_broll(draw, scene, W, H, fx, fy, f_lg, f_md, phase, p, f_sm):
    key_phrase = scene.get("key_phrase", "B-roll")
    draw.text((W // 2, H // 2), key_phrase, fill=(255, 255, 255, 200), font=f_md, anchor="mm")
    cx, cy = W // 2, H // 2
    eps = int(4 * abs(np.sin(p * 1.5)))
    draw.ellipse([cx - eps, cy - eps, cx + eps, cy + eps], outline=(255, 180, 0, 150), width=2)

def fonts_for(W, H):
    base = max(24, int(min(W, H) * 0.03))
    try:
        f_lg = ImageFont.truetype(str(FONT_PATH), base + 24)
        f_md = ImageFont.truetype(str(FONT_PATH), base + 10)
        f_sm = ImageFont.truetype(str(FONT_PATH), base)
    except Exception:
        f_lg = f_md = f_sm = ImageFont.load_default()
    return f_lg, f_md, f_sm


def make_frame(t, total, script=None, layers=None, orientation="vertical"):
    W, H = CANVAS[orientation]
    img = Image.new("RGBA", (W, H), (10, 12, 20, 255))
    draw = ImageDraw.Draw(img)
    if layers and layers.get("bg"):
        img.paste(layers["bg"], (0, 0))
    draw_layered_background(img, t)
    if layers and layers.get("grid"):
        img.paste(layers["grid"], (0, 0), layers["grid"])
    if layers and layers.get("vignette"):
        img.paste(layers["vignette"], (0, 0), layers["vignette"])
    if layers and layers.get("accent_bar"):
        img.paste(layers["accent_bar"], (0, 0))
    if layers and layers.get("pill_tag"):
        img.paste(layers["pill_tag"], (0, 0))
    p = min(max(t / total, 0.0), 1.0) if total > 0 else 0.0
    bar_h = int(20 * p)
    draw.rectangle([0, H - 20, W, H - 20 + bar_h], fill=(255, 255, 255, 180))
    draw_brand_badge(draw, W, H, t)
    if script and "scenes" in script:
        scene_start = 0.0
        for scene in script["scenes"]:
            dur = float(scene.get("duration_sec", 0))
            scene_end = scene_start + dur
            if scene_start <= t < scene_end:
                scene_rel = t - scene_start
                fx = float(scene.get("focus_x", 0.5))
                fy = float(scene.get("focus_y", 0.5))
                draw_scene(draw, scene, scene_rel, dur, W, H, fx, fy,
                           fonts_for(W, H), layers, scene_index=0)
                break
            scene_start = scene_end
    return img


def main():
    ap = argparse.ArgumentParser(description="Render 2D motion graphics (vertical/horizontal)")
    ap.add_argument("total_sec", nargs="?", type=float, default=None)
    ap.add_argument("out_path", nargs="?", default=str(ROOT / "temp" / "scenes.mp4"))
    ap.add_argument("--orientation", choices=VALID_ORIENTATION, default="vertical")
    args = ap.parse_args()

    script = load_latest_script()
    if args.total_sec is None:
        total = sum(float(sc.get("duration_sec", 0)) for sc in (script.get("scenes", []) if script else [])) if script else 0.0
        if not total > 0:
            total = 10.0
        args.total_sec = total

    W, H = CANVAS[args.orientation]
    layers = pre_cache_layers(W, H)

    out = Path(args.out_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    def build_cmd(codec):
        return ["ffmpeg", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}",
                "-r", str(FPS), "-i", "-", "-y", "-an", "-c:v", codec,
                "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]

    cmd = build_cmd("h264_nvenc")
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    n_frames = int(args.total_sec * FPS)
    for i in range(n_frames):
        frame = make_frame(i / FPS, args.total_sec, script, layers, orientation=args.orientation)
        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        cmd = build_cmd("libx264") + ["-preset", "veryfast"]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        for i in range(n_frames):
            frame = make_frame(i / FPS, args.total_sec, script, layers, orientation=args.orientation)
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        proc.wait()
    print(f"[OK] Rendered {n_frames} frames -> {out}")

if __name__ == "__main__":
    main()

