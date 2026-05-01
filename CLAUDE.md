# CLAUDE.md - Ranking List Capture Project

## Project Overview

Automated screenshot capture tool for a game ranking list. Uses template matching (pyautogui + opencv) to locate the ranking window on screen, then captures rank/name/power columns across 12 pages (100 players, 9 per page). The game blocks simulated input, so page navigation relies on monitoring the page number display (e.g. "1/12") between arrow buttons — user manually clicks the arrow, script auto-detects the page flip via pixel diff and captures the next page.

## Key Files

- `capture_ranking.py` — Main capture script (debug mode: verify positioning; `--full` mode: capture all 12 pages)
- `feature/` — Template images for title bar, left/right arrows, and panorama reference
- `screenshots/` — Output directory for captured images
- `requirements.txt` — pyautogui, pillow, opencv-python

## Python Environment

- **Always use the project virtual environment**: `.venv/`
- Python path: `.venv/Scripts/python.exe`
- Install all dependencies into `.venv`, never into system Python or other projects
- `pip install` commands must use `.venv/Scripts/python.exe -m pip install`
- Run scripts with `.venv/Scripts/python.exe <script>`

## Project Permissions

- **At the start of every new conversation**, check if `.claude/settings.local.json` has broad project-level permissions.
- If permissions are missing or too narrow, proactively ask the user to grant project-level permissions before doing any work.
- Required permissions: `Bash(python *)`, `Bash(pip *)`, `Read`, `Write`, `Edit`, `Glob`, `Grep`, plus basic shell commands.

## Configuration Notes

- Title bar located on screen via `feature/title.jpg` template matching (confidence 0.8)
- Data area: 945px left of title, 35px below title bottom, 730x650px (9 data rows, excludes player's own row)
- Columns captured: rank (120px), name (205px), power (125px)
- Page number region: centered between left/right arrows (120x30px), monitored for pixel diff > 80000 to detect page flip
- Game blocks all simulated clicks/keyboard input — only mouse movement works
- Arrows found via template matching (`feature/arrow_left.png`, `feature/arrow_right.png`, confidence 0.85)
