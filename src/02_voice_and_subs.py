#!/usr/bin/env python
"""Karaoke .ass subtitles from the script narration (Roman-script Hinglish).
Generates ASS with VegaBold.ttf font, size ~72, Alignment=2, MarginV~180.
Also synthesizes a voiceover audio file (output/voiceover.wav) via edge-tts or fallback.
"""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "output"
VOICE_WAV = ROOT / "input" / "voice.wav"
DEFAULT_NARRATION = "Aaj ke time mein AI tools ka zyada istemal ho raha hai"


def load_narration():
    scripts = list(OUTPUT_DIR.glob("script_*.json"))
    if not scripts:
        return DEFAULT_NARRATION
    latest = max(scripts, key=lambda p: p.stat().st_mtime)
    return json.loads(latest.read_text()).get("narration", DEFAULT_NARRATION)


def transcribe_words(narration):
    return narration.replace(",", " ").replace(".", " ").split()


def write_ass(words, total_dur=40.0, path=None):
    path = path or (OUTPUT_DIR / "karaoke_subs.ass")
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: 1080",
        "PlayResY: 1920",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: Kara, VegaBold, 72, &H00FFFFFF, &H000000FF, &H00000000, &H00000000, 1, 0, 0, 0, 100, 100, 0, 0, 2, 3, 0, 2, 50, 50, 180, 0",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    n = max(len(words), 1)
    for i, w in enumerate(words):
        start = total_dur * i / n
        end = total_dur * (i + 1) / n
        lines.append(f'Dialogue: 0, {start:.2f}, {end:.2f}, Kara, {w}, 50, 50, 180, 0, "{w}"')
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def synthesize_voiceover(narration, total_dur=40.0):
    """Synthesize narration via edge-tts, convert to wav, pad to total_dur."""
    mp3_path = OUTPUT_DIR / "voiceover.mp3"
    wav_path = OUTPUT_DIR / "voiceover.wav"
    cli = str(ROOT / ".venv" / "Scripts" / "edge-tts.exe")
    try:
        # Use list args to avoid shell parsing issues
        subprocess.run([cli, "--text", narration, "--voice", "en-IN-PrabhatNeural",
                        "--rate", "+15%", "--volume", "+0%", "--write-media", str(mp3_path)],
                       check=True, capture_output=True)
        # Convert to wav
        subprocess.run(["ffmpeg", "-y", "-i", str(mp3_path),
                        "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "1", str(wav_path)],
                       check=True, capture_output=True)
        # Pad to total_dur
        subprocess.run(["ffmpeg", "-y", "-i", str(wav_path), "-af", f"apad=pad_dur={total_dur}",
                        "-c:a", "pcm_s16le", str(wav_path)],
                       check=True, capture_output=True)
        return wav_path
    except Exception as e:
        print(f"[!] edge-tts failed: {e}; falling back to intro_signature.wav")
        # Fallback: use intro_signature.wav (2s) and pad with silence to total_dur
        intro_sig = ROOT / "assets" / "audio" / "intro_signature.wav"
        if intro_sig.is_file():
            subprocess.run(["ffmpeg", "-y", "-i", str(intro_sig), "-af", f"apad=pad_dur={total_dur}",
                            "-c:a", "pcm_s16le", str(wav_path)],
                           check=True, capture_output=True)
            return wav_path
        # Last resort: generate sine tone of total_dur
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"sine=frequency=440:duration={total_dur}",
                        "-c:a", "pcm_s16le", str(wav_path)],
                       check=True, capture_output=True)
        return wav_path


def main():
    narration = load_narration()
    words = transcribe_words(narration)
    ass_path = write_ass(words, total_dur=40.0)
    try:
        wav_path = synthesize_voiceover(narration, total_dur=40.0)
        print(f"[OK] Voiceover audio written to {wav_path}")
    except Exception as e:
        print(f"[!] Voiceover synthesis failed: {e}")
    print(f"[OK] Karaoke .ass written to {ass_path} ({len(words)} words)")


if __name__ == "__main__":
    main()