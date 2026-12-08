\# Hardware \& Windows Constraints



\- \*\*Target OS:\*\* Windows 11. Always use `pathlib.Path` for file paths, `.venv\\Scripts\\python.exe` for commands, and PowerShell-compatible shell syntax.

\- \*\*Memory Ceiling (8 GB RAM / 4 GB VRAM):\*\*

&#x20; - Never load local LLMs or heavy video diffusion models. All LLM reasoning uses OpenRouter API.

&#x20; - Keep `faster-whisper` strictly on `small` model with `compute\_type="int8"`.

&#x20; - Never process multiple videos in parallel. Render one scene/video sequentially and clean `temp/` immediately after each render.

&#x20; - For 2D motion graphics (`Pillow` + `matplotlib` + `numpy`), pipe raw RGBA frames directly into FFmpeg stdin rather than writing thousands of PNGs to disk.

&#x20; - Encode video with `h264\_nvenc` wrapped in a try/except fallback to `libx264 -preset veryfast`.

