# RepCheck — Evidence-Backed AI Squat Analysis

RepCheck is a consumer-facing prototype that analyzes side-view barbell squat videos against the supplied **Low-Bar Back Squat reference document** (`Document_for_skill.pdf`, cited strictly as **Ref pp. 1–35** / combined PDF pp. 4–38).

Its design goal is **trustworthy evidence over confident guesswork**: every finding ties to a specific frame/timestamp, cites exact reference pages, visually distinguishes **observed** vs. **estimated** landmarks, refuses to invent numeric thresholds as document rules, and explicitly outputs **`cannot assess`** when a weight plate, camera angle, or side-view limitation hides the evidence.

---

## Key Features

- **Reusable, live-editable agent skill (`skills/low_bar_squat.md`)**
  - 14 structured rules covering every criterion in Ref pp. 1–35, each tagged as `assessable`, `partial`, `requires_context`, or `not_assessable` from a side view.
  - Loaded **fresh from disk on every run**—edit any rule in the **Rulebook** tab and click **Save & re-assess** to see a before/after verdict diff in a few seconds without re-tracking video or editing code.
- **Deterministic computer vision (no LLM guessing pixels)**
  - **MediaPipe Pose Landmarker (Heavy)** tracks body landmarks with per-joint confidence scores.
  - **Two-stage barbell tracker:** OpenCV `HoughCircles` detects the circular weight plate, refines onto the inner barbell sleeve, tracks with **CSRT + template-match confidence**, and runs a **motion-consistency check** to reject static background clutter.
  - **Plate-occlusion detector:** caps MediaPipe's synthetic high visibility scores when head/shoulder landmarks fall behind the circular weight plate.
  - **1-click bar calibration:** click the barbell end on any frame to re-track manually if auto-detect misses.
- **Deterministic post-LLM guardrail validator**
  - Validates every `Ref p. X` citation against the active skill file, forces `cannot_assess` for side-view blind spots, occluded joints, borderline depth reps, and unsuitable videos, and backfills any rule omitted by a truncated response.
- **Calm, single-screen consumer UI**
  - Drag-and-drop upload (`MP4, MOV, WebM, M4V, AVI, MKV`, max `100 MB`, max `90s`), 6-step live progress bar, **Criterion × Rep overview matrix**, synced `<canvas>` overlays, focused single-finding **Inspector** with `←` / `→` keyboard stepping, expandable `Show more` citations/text, **By rep**, and **Side-view limits** tabs.

---

## Quick Start (Local)

### Prerequisites
- **Python 3.11+** (tested on **Python 3.13**, Windows 11)
- **Node.js 18+** and `npm` (tested on **Node v22.17**)
- **`ffmpeg`** *(optional, recommended for browser transcoding of `.mov` / HEVC uploads)*

#### Installing Python on Windows (avoiding Microsoft Store stubs)
Before Python is installed, Windows includes placeholder stubs at `%LocalAppData%\Microsoft\WindowsApps\python.exe` (and `python3.exe`) that report version `0.0.0.0` or open the Microsoft Store, and `py` is not installed yet.

Install Python 3.13 with either option:
- **Option A (`winget`):**
  ```powershell
  winget install -e --id Python.Python.3.13
  ```
- **Option B (python.org installer):** download from https://www.python.org/downloads/ and make sure both **"Add python.exe to PATH"** and **"py launcher"** are checked.

If `python` or `python3` still opens the Microsoft Store after installing, disable their **App Execution Aliases** in Windows: **Settings → Apps → Advanced app settings → App execution aliases** → turn off `python.exe` and `python3.exe`.

> **Note:** On Windows, `winget` commonly installs `py.exe` to `%LocalAppData%\Programs\Python\Launcher\py.exe` (not `C:\Windows\py.exe`) and Python to `%LocalAppData%\Programs\Python\Python313\python.exe`. Restart your PowerShell / IDE window after installing—or reload `PATH` in the current PowerShell session:
> ```powershell
> $env:Path = [Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [Environment]::GetEnvironmentVariable("Path","User")
> ```

---

### Option 1 — One-Command Launch (Recommended)

Both `start.ps1` (Windows) and `start.sh` (macOS / Linux) **bootstrap first-time setup automatically**:
- Refresh `PATH` (Windows) and locate Python `3.11+` (skipping `WindowsApps` stubs and checking `%LocalAppData%\Programs\Python\...`)
- Verify Node.js `18+` and `npm`
- Warn (without blocking) if `.env` is missing
- Create `backend\.venv` if missing
- Install `backend\requirements.txt` if core imports (including OpenCV CSRT) are missing
- Run `npm install` inside `frontend\` if `frontend\node_modules\.bin\vite` is missing
- Launch both backend and frontend servers

1. *(Optional, for Groq LLM coaching)* Copy `.env.example` to `.env` at the **repo root** and add `GROQ_API_KEY`:
   ```powershell
   Copy-Item .env.example .env
   ```
2. Run from the **repo root** (`RepCheck\`):

   **Windows PowerShell:**
   ```powershell
   .\start.ps1
   ```

   **macOS / Linux:**
   ```bash
   chmod +x start.sh
   ./start.sh
   ```

3. Open **http://localhost:5173** in your browser.  
   *(Backend health check: http://127.0.0.1:8000/api/health)*

*(First run takes ~1–2 minutes to install Python/Node dependencies, and `pose_landmarker_heavy.task` (~30 MB) downloads automatically into `backend/models/` on the first video analysis.)*

---

### Option 2 — Manual Setup & Launch

Always run each command from its **explicit subfolder** (`RepCheck\backend` or `RepCheck\frontend`—running `npm install` from the repo root will fail because `package.json` lives in `frontend\`).

#### 1. Backend (run from `RepCheck\backend\`)
```powershell
cd backend

# Create virtual environment
py -3.13 -m venv .venv
# Fallback if `py` is not yet on PATH in this terminal:
# & "$env:LocalAppData\Programs\Python\Launcher\py.exe" -3.13 -m venv .venv

# Install dependencies
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Start backend server (Terminal 1)
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

#### 2. Frontend (run from `RepCheck\frontend\`)
```powershell
cd frontend
npm install

# Start frontend dev server (Terminal 2)
npm run dev
```

*(macOS / Linux manual equivalents: use `python3 -m venv .venv` and `./.venv/bin/python` inside `backend/`, and `cd frontend && npm install && npm run dev`.)*

Open **http://localhost:5173** in your browser.

---

## Configuration (`.env`)

Copy `.env.example` to `.env` at the repository root. Never commit `.env` (it is ignored by `.gitignore`).

| Variable | Required | Default | Purpose |
| :--- | :---: | :--- | :--- |
| `GROQ_API_KEY` | For LLM mode | *(blank)* | Enables Groq rulebook assessment. Without it, RepCheck runs in clearly labeled deterministic fallback mode. |
| `GROQ_TEXT_MODEL` | No | *(auto)* | Override model ID; otherwise auto-discovered from Groq `/openai/v1/models`. |
| `GROQ_VISION_MODEL` | No | *(auto)* | Override vision model ID for optional start/bottom snapshot checks (skips cleanly if unavailable on account). |
| `MAX_UPLOAD_MB` | No | `100` | Maximum uploaded video size in MB. |
| `MAX_VIDEO_SECONDS` | No | `90` | Maximum video duration in seconds. |
| `PORT` | No | `8000` | Backend port. |
| `CORS_ORIGINS` | No | `http://localhost:5173,http://127.0.0.1:5173` | Allowed frontend origins. |

---

## Troubleshooting (Windows)

- **`py : The term 'py' is not recognized`**  
  Python isn't installed yet or isn't on `PATH` in this window. Install with `winget install -e --id Python.Python.3.13` (or from https://www.python.org/downloads/ with **"Add python.exe to PATH"** and **"py launcher"** enabled), then **restart PowerShell / your IDE**—or reload `PATH` using the one-liner above. Direct fallback path:
  ```powershell
  & "$env:LocalAppData\Programs\Python\Launcher\py.exe" -3.13 -m venv .venv
  ```
- **`python` / `python3` prints nothing, opens Microsoft Store, or reports `0.0.0.0`**  
  That's the Windows Store App Execution Alias stub at `%LocalAppData%\Microsoft\WindowsApps\python.exe`. Disable `python.exe` and `python3.exe` under **Settings → Apps → Advanced app settings → App execution aliases**. (`.\start.ps1` automatically skips `WindowsApps` stubs.)
- **`ENOENT: Could not read package.json` when running `npm install`**  
  `package.json` is inside `frontend\`, not the repo root. Run `cd frontend` before `npm install` or `npm run dev` (or just run `.\start.ps1` from the repo root).
- **`'vite' is not recognized as an internal or external command`**  
  Frontend packages haven't been installed yet. Run `cd frontend; npm install` (or run `.\start.ps1`, which checks `frontend\node_modules\.bin\vite.cmd` automatically).
- **App shows "Running in fallback mode"**  
  Create `.env` from `.env.example` at the repo root and set `GROQ_API_KEY`. The backend reloads `.env` dynamically—no restart needed.
- **`.mov` / HEVC video won't play in browser**  
  Install `ffmpeg` so RepCheck can transcode uploads to browser-friendly H.264 MP4 automatically.

---

## Project Layout

```text
RepCheck/
├── skills/
│   └── low_bar_squat.md        # Editable document-derived rulebook (Ref pp. 1–35)
├── backend/
│   ├── main.py                 # FastAPI endpoints & async job pipeline
│   ├── vision.py               # MediaPipe Pose + 2-stage OpenCV CSRT + plate occlusion check
│   ├── metrics.py              # Rep segmentation, angles, midfoot & framing usability checks
│   ├── agent.py                # Groq LLM agent + citation/occlusion guardrails + rule diff
│   ├── skill_loader.py         # Live parser & SHA-256 versioning for skills/low_bar_squat.md
│   ├── config.py               # Env config & explicitly labeled APP_HEURISTICS (not PDF rules)
│   └── requirements.txt
├── frontend/
│   └── src/
│       ├── App.tsx             # Upload flow, matrix + single inspector, side-view limits
│       ├── components/
│       │   ├── VideoOverlayPlayer.tsx  # Synced <canvas> overlay + 1-click bar calibration
│       │   ├── SkillEditor.tsx         # Compact rulebook accordion, Markdown editor & reset
│       │   └── ExpandableText.tsx      # Inline Show more / Show less toggles
│       ├── types.ts
│       └── index.css           # Calm daylight editorial styling
├── docs/
│   ├── BUILD_NOTE.md           # Architecture, time, cost estimates, trade-offs & limits
│   ├── AI_USAGE.md             # What was delegated, verified, and 5 real bugs caught & fixed
│   ├── EVIDENCE.md             # Verification on common sample + 45° difficult recording
│   └── evidence/               # Annotated before-and-after verification frames
├── .env.example
├── start.ps1 / start.sh
└── README.md
```

---

## Documentation

- [Build Note](docs/BUILD_NOTE.md) — architecture, stack, time spent, cost estimates, trade-offs, and known limitations.
- [AI Usage Account](docs/AI_USAGE.md) — delegation, human/visual verification, and real failures caught and fixed.
- [Verification Evidence](docs/EVIDENCE.md) — verified runs on the common sample (`TRvg083BrXY`) and a difficult 45° angled recording (`2u8-SuPeAas`).
- [Agent Skill](skills/low_bar_squat.md) — inspectable, editable rulebook citing `Ref pp. 1–35`.
