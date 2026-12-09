#!/usr/bin/env python
"""Voiceover cleaning + karaoke subtitles (.ass).

Pipeline:
  1) Detect user audio: input/audio1.mp3 -> input/voice.wav -> edge-tts fallback.
  2) Clean to output/voiceover_clean.wav (44.1 kHz mono PCM):
       highpass=f=85, afftdn=nr=10:nf=-25, acompressor + equalizer,
       loudnorm=I=-16:TP=-1.5:LRA=11
  3) Measure real duration via ffprobe (no hardcoded 40s).
  4) Generate karaoke .ass when subtitle_mode != "none":
       - faster-whisper small/int8 for word timestamps (Roman Hinglish prompt / en).
       - VegaBold.ttf font (Roman-script only, avoids missing-glyph boxes).
       - Alignment=2, MarginV~180, size ~72.
  5) Subtitle modes: hinglish | english | none (skips .ass). Roman-script only.
"""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INPUT_DIR = ROOT / "input"
OUTPUT_DIR = ROOT / "output"
ASSETS_DIR = ROOT / "assets"
TEMP_DIR = ROOT / "temp"

VEGA_BOLD = ASSETS_DIR / "fonts" / "VegaBold.ttf"
MANGAL = ASSETS_DIR / "fonts" / "Mangal.ttf"
DEFAULT_NARRATION = "Aaj ke time mein AI tools ka zyada istemal ho raha hai"


def load_latest_script():
    scripts = list(OUTPUT_DIR.glob("script_*.json"))
    if not scripts:
        return None
    latest = max(scripts, key=lambda p: p.stat().st_mtime)
    with open(latest, "r", encoding="utf-8") as f:
        return json.load(f)


def get_user_audio():
    """Return (Path, is_mp3) for the first available user audio file."""
    mp3 = INPUT_DIR / "audio1.mp3"
    if mp3.is_file():
        return mp3, True
    wav = INPUT_DIR / "voice.wav"
    if wav.is_file():
        return wav, False
    return None, False


def get_audio_duration(audio_path):
    """Return duration in seconds via ffprobe."""
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path)],
            stderr=subprocess.DEVNULL, text=True
        )
        return float(out.strip())
    except Exception:
        return None


def clean_voiceover(input_audio, output_path):
    """Apply FFmpeg clean chain and write 44.1kHz mono PCM WAV."""
    TEMP_DIR.mkdir(parents=True, exist_ok=True)
    temp_wav = TEMP_DIR / "voiceover_raw.wav"
    subprocess.run([
        "ffmpeg", "-y", "-i", str(input_audio),
        "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "1", str(temp_wav)
    ], check=True, capture_output=True)
    af = (
        "highpass=f=85,"
        "afftdn=nr=10:nf=-25,"
        "acompressor=threshold=-18dB:ratio=3:attack=5:release=50,"
        "equalizer=f=3200:t=q:w=1.5:g=2.5,"
        "loudnorm=I=-16:TP=-1.5:LRA=11"
    )
    subprocess.run([
        "ffmpeg", "-y", "-i", str(temp_wav), "-af", af,
        "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "1", str(output_path)
    ], check=True, capture_output=True)
    try:
        temp_wav.unlink()
    except Exception:
        pass
    return output_path


def transcribe_with_whisper(audio_path, language_mode):
    """Return list of (word, start, end) via faster-whisper small/int8."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        print("[!] faster-whisper not installed; skipping word-level timestamps")
        return None
    if language_mode == "hinglish":
        lang = None  # no language code; Roman Hinglish prompt steers output
        prompt = "Yeh Roman script Hinglish hai. Aaj ke time mein AI tools ka zyada istemal ho raha hai."
    elif language_mode == "english":
        lang = "en"
        prompt = ""
    else:
        return None
    try:
        model = WhisperModel("small", device="cpu", compute_type="int8")
        segments, _ = model.transcribe(str(audio_path), language=lang, initial_prompt=prompt,
                                       word_timestamps=True, vad_filter=True)
        words = []
        for seg in segments:
            if seg.words:
                for w in seg.words:
                    word = w.word.strip()
                    if word:
                        words.append((word, w.start, w.end))
        return words
    except Exception as e:
        print(f"[!] Whisper transcription failed: {e}")
        return None


def write_ass(words_with_ts, total_dur, language_mode, path):
    """Write karaoke .ass. words_with_ts = list of (word,start,end) or None -> fallback."""
    # Roman-script only (hinglish/english); VegaBold avoids missing-glyph boxes.
    font_name = "VegaBold"
    fontsize = 72
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: 1080",
        "PlayResY: 1920",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Kara, {font_name}, {fontsize}, &H00FFFFFF, &H000000FF, &H00000000, &H00000000, 1, 0, 0, 0, 100, 100, 0, 0, 2, 3, 0, 2, 50, 50, 180, 0",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    if words_with_ts:
        for word, start, end in words_with_ts:
            word = word.replace("{", "\\{").replace("}", "\\}")
            lines.append(f'Dialogue: 0, {start:.2f}, {end:.2f}, Kara, {word}, 50, 50, 180, 0, "{word}"')
    else:
        narration = " ".join(w for w, _, _ in words_with_ts) if words_with_ts else DEFAULT_NARRATION
        words = narration.replace(",", " ").split()
        n = max(len(words), 1)
        for i, w in enumerate(words):
            start = total_dur * i / n
            end = total_dur * (i + 1) / n
            lines.append(f'Dialogue: 0, {start:.2f}, {end:.2f}, Kara, {w}, 50, 50, 180, 0, "{w}"')
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def synthesize_voiceover(narration, total_dur):
    """Fallback: edge-tts -> output/voiceover_clean.wav padded to total_dur."""
    mp3_path = OUTPUT_DIR / "voiceover.mp3"
    wav_path = OUTPUT_DIR / "voiceover_clean.wav"
    cli = str(ROOT / ".venv" / "Scripts" / "edge-tts.exe")
    try:
        subprocess.run([cli, "--text", narration, "--voice", "en-IN-PrabhatNeural",
                        "--rate", "+15%", "--volume", "+0%", "--write-media", str(mp3_path)],
                       check=True, capture_output=True)
        temp_pad = TEMP_DIR / "voiceover_padded.wav"
        subprocess.run(["ffmpeg", "-y", "-i", str(mp3_path),
                        "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "1", str(temp_pad)],
                       check=True, capture_output=True)
        subprocess.run(["ffmpeg", "-y", "-i", str(temp_pad),
                        "-af", f"apad=pad_dur={total_dur}",
                        "-acodec", "pcm_s16le", str(wav_path)],
                       check=True, capture_output=True)
        try:
            temp_pad.unlink()
        except Exception:
            pass
        return wav_path
    except Exception as e:
        print(f"[!] edge-tts failed: {e}; using intro_signature.wav as last resort")
        intro_sig = ASSETS_DIR / "audio" / "intro_signature.wav"
        if intro_sig.is_file():
            subprocess.run(["ffmpeg", "-y", "-i", str(intro_sig),
                            "-af", f"apad=pad_dur={total_dur}",
                            "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "1", str(wav_path)],
                           check=True, capture_output=True)
            return wav_path
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi",
                        "-i", f"sine=frequency=440:duration={total_dur}",
                        "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "1", str(wav_path)],
                       check=True, capture_output=True)
        return wav_path


def main():
    strategy_path = ROOT / "memory" / "strategy.json"
    if strategy_path.exists():
        with open(strategy_path, "r", encoding="utf-8") as f:
            strategy = json.load(f)
    else:
        strategy = {}
    subtitle_mode = strategy.get("subtitle_mode", "hinglish")

    script = load_latest_script()
    narration = script.get("narration", DEFAULT_NARRATION) if script else DEFAULT_NARRATION

    user_audio, is_mp3 = get_user_audio()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    clean_wav = OUTPUT_DIR / "voiceover_clean.wav"

    if user_audio:
        print(f"[OK] Using user audio: {user_audio}")
        clean_voiceover(user_audio, clean_wav)
        duration = get_audio_duration(clean_wav)
        if duration is None:
            duration = get_audio_duration(user_audio) or 40.0
    else:
        print("[!] No user audio; using edge-tts fallback")
        duration = 40.0
        clean_wav = synthesize_voiceover(narration, duration)
        duration = get_audio_duration(clean_wav) or duration

    print(f"[OK] Clean voiceover: {clean_wav} ({duration:.2f}s)")

    if subtitle_mode != "none":
        ass_path = OUTPUT_DIR / "karaoke_subs.ass"
        words_ts = transcribe_with_whisper(clean_wav, subtitle_mode)
        write_ass(words_ts, duration, subtitle_mode, ass_path)
        print(f"[OK] Karaoke .ass written to {ass_path} (mode={subtitle_mode})")
    else:
        print("[OK] Subtitle mode = none; skipping .ass generation")


if __name__ == "__main__":
    main()