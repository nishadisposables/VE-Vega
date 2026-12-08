\# Development Discipline



\- \*\*Plan Before Acting:\*\* Always present the file tree and architecture plan in Plan Mode and wait for approval before creating or modifying files.

\- \*\*Modular Edits:\*\* Keep each pipeline stage (`00` through `06` + `dashboard.py`) in its own single-purpose script under `src/`. Never merge everything into one monolithic file.

\- \*\*Verify Every Step:\*\* After creating a script, run a lightweight syntax/dry-run check (`py\_compile` or `--dry-run`) before moving to the next script.

\- \*\*No Unrequested Refactors:\*\* Do not rename database columns in `memory/vega.db` or keys in `memory/strategy.json` without updating all downstream scripts (`01` through `06` and `dashboard.py`).

