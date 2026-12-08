@echo off
cd /d "%~dp0"
set PYTHONPATH=%CD%
if not exist ".venv\Scripts\streamlit.exe" (
    echo [ERROR] Streamlit not found in .venv. Installing...
    ".venv\Scripts\python.exe" -m pip install streamlit
)
echo Starting Vega Dashboard at http://localhost:8501 ...
".venv\Scripts\streamlit.exe" run "src\dashboard.py"
pause

