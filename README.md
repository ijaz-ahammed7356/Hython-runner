# Hython Runner Tool

Lightweight desktop tool to run Houdini template .hip files headlessly using Hython.

Features
- Browse sequences/shots/characters/versions from the production path
- Select a Houdini template (.hip) and run /out nodes named `preprocess`, `process`, `postprocess`
- Run only selected stages
- Stream live logs from Hython

Setup (Windows)
1. Create a Python 3.8+ virtualenv and activate it.

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

2. Edit `settings.json` to set `project_shots_root`, `templates_dir`, and `hython_executable`.

3. Run the GUI:

```powershell
python run_gui.py
```

Notes
- This tool launches Hython as a subprocess. Ensure Hython is available and licensed on your machine.
- The included `hython_script/run_nodes.py` is executed by Hython inside the Houdini environment and expects the `hou` module to be present.
