\# Visuals, Language \& Hybrid Topic Rules



\- \*\*100% Local Visuals:\*\* Never add Pexels, Pixabay, Unsplash, or external stock/AI image APIs. Every visual scene must be rendered locally in Python (`Pillow` + `matplotlib` + `numpy`) or cut from user files in `assets/face\_clips/`.

\- \*\*Language Formatting:\*\*

&#x20; - Default `language\_mode` is `"hinglish"` written strictly in \*\*Roman script\*\* (e.g., `"Aaj ke time mein..."`), never Devanagari, so `.ass` karaoke subtitles render cleanly without missing-glyph boxes.

&#x20; - Configure `faster-whisper` with a Roman-script Hinglish `initial\_prompt` to prevent Devanagari transcription drift.

\- \*\*Video Modes:\*\*

&#x20; - `faceless`: Must prepend/overlay `assets/audio/intro\_signature.wav` processed with FFmpeg `aecho=0.8:0.88:120:0.4` during the first 2 seconds alongside an animated brand name badge.

&#x20; - `face`: Must trim dead air from `assets/face\_clips/` using FFmpeg `silenceremove` and intercut with 2D motion-graphic scenes.

\- \*\*Hybrid Topic Queue:\*\* Always check `memory/topics\_queue.txt` for unused lines before falling back to weighted `content\_pillars` in `memory/strategy.json`.

