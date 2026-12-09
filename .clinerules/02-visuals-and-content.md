# Visuals, Audio, Language & Hybrid Topic Rules

- **100% Local Visuals:** Never add Pexels, Pixabay, Unsplash, or external stock/AI image APIs. Every visual scene must be rendered locally in Python (`Pillow` + `matplotlib` + `numpy`) piped as raw RGBA frames into FFmpeg stdin, or cut from user files in `assets/face_clips/`. Pre-cache reusable backgrounds, vector-style shapes/cards/charts, and smooth easing functions (`ease_out_cubic`, spring/snap transitions) to keep rendering crisp within 8 GB RAM / 4 GB VRAM without writing thousands of PNGs to disk.
- **Language Formatting:**
  - Default `language_mode` is `"hinglish"` written strictly in **Roman script** (e.g., `"Aaj ke time mein..."`), never Devanagari, so `.ass` karaoke subtitles render cleanly without missing-glyph boxes. Always read/write JSON, text, and `.ass` files with `encoding="utf-8"`.
  - Configure `faster-whisper` (`small`, `compute_type="int8"`) with a Roman-script Hinglish `initial_prompt` to prevent Devanagari transcription drift.
- **Voiceover Cleaning & Audio Quality:**
  - When a user voiceover recording (`input/audio1.mp3` or `input/voice.wav`) is present, clean it via FFmpeg before subtitle alignment or final muxing (`highpass=f=85`, gentle `afftdn` noise reduction, `acompressor`, subtle presence EQ, and `loudnorm=I=-16:TP=-1.5:LRA=11` to `output/voiceover_clean.wav`).
  - Use actual measured audio duration (via `ffprobe`) rather than hardcoded durations whenever audio is present.
- **Video Modes & Meta Edits Handoff:**
  - `faceless`: Prepend/overlay `assets/audio/intro_signature.wav` processed with FFmpeg `aecho=0.8:0.88:120:0.4` during the first 2 seconds alongside an animated brand name badge, followed by 2D motion-graphic scenes at constant `30fps` (`1080x1920`, `yuv420p`, AAC `44.1kHz`).
  - `face`: Trim dead air from `assets/face_clips/` using FFmpeg `silenceremove` and intercut with 2D motion-graphic scenes.
  - Support clean visual/audio export (without baked-in subtitles when toggled off) so segments can be spliced cleanly with original footage inside Meta's Edits app.
- **Hybrid Topic Queue:** Always check `memory/topics_queue.txt` for unused lines before falling back to weighted `content_pillars` in `memory/strategy.json`.