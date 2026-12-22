# RepCheck — Evidence-Backed AI Squat Analysis

RepCheck is a consumer-facing prototype that analyzes side-view barbell squat videos against the supplied **Low-Bar Back Squat reference document** (`Document_for_skill.pdf`, cited strictly as **Ref pp. 1–35** / combined PDF pp. 4–38).

Its design goal is **trustworthy evidence over confident guesswork**: every finding ties to a specific frame/timestamp, cites exact reference pages, visually distinguishes **observed** vs. **estimated** landmarks, refuses to invent numeric thresholds as document rules, and explicitly outputs **`cannot assess`** when a weight plate, camera angle, or side-view limitation hides the evidence.

---

## Key Features

- **Reusable, live-editable agent skill (`skills/low_bar_squat.md`)**
  - 14 structured rules covering every criterion in Ref pp. 1–35, each tagged as `assessable`, `partial`, `requires_context`, or `not_assessable` from a side view.
  - Loaded **fresh from disk on every run**—edit any rule in the **Rulebook (Skill)** tab and click **Save & re-assess current video** to see a before/after verdict diff in ~1–2 seconds without re-tracking video or editing code.
- **Deterministic computer vision (no LLM guessing pixels)**
  - **MediaPipe Pose Landmarker (Heavy)** tracks body landmarks with per-joint confidence scores.
  - **Two-stage barbell tracker:** OpenCV `HoughCircles` detects the circular weight plate, refines onto the inner barbell sleeve, tracks with **CSRT + template-match confidence**, and runs a **motion-consistency check** to reject static background clutter.
  - **Plate-occlusion detector:** caps MediaPipe's synthetic high visibility scores when head/shoulder landmarks fall behind the circular weight plate.
  - **1-click bar calibration:** click the barbell end on any frame to re-track manually if auto-detect misses.
- **Deterministic post-LLM guardrail validator**
  - Validates every `Ref p. X` citation against the active skill file.
  - Forces `cannot_assess` for side-view blind spots, occluded joints, borderline depth reps, and unsuitable videos—logging every override transparently in the UI.
- **Clean daylight consumer UI**
  - Drag-and-drop upload (`MP4, MOV, WebM, M4V, AVI, MKV`, max `100 MB`, max `90s`), live stage progress, recording tips, synchronized `<canvas>` overlays with criterion focus, confidence timeline strips, and clickable timestamp jumps.

---

## Quick Start (Local)

### Prerequisites
- Python **3.11+** (tested on **Python 3.13**, Windows 11)
- Node.js **18+** (tested on **Node v22.17**)
- `ffmpeg` (optional, recommended for browser transcoding of `.mov`/HEVC uploads)

### 1. Configure environment variables (no secrets committed)
Copy `.env.example` to `.env` at the repository root and add your Groq API key:

```powershell
Copy-Item .env.example .env
```

Required / optional variable names in `.env`:
- `GROQ_API_KEY` *(required for LLM agent mode; without it, RepCheck runs in clearly labeled deterministic fallback mode)*
- `GROQ_TEXT_MODEL` *(optional — auto-discovers an active Groq model via `/openai/v1/models` if blank)*
- `GROQ_VISION_MODEL` *(optional — auto-discovers an active Groq vision model for bottom-frame snapshot checks if blank)*
- `MAX_UPLOAD_MB` *(optional, default `100`)*
- `MAX_VIDEO_SECONDS` *(optional, default `90`)*
- `PORT` *(optional, default `8000`)*
- `CORS_ORIGINS` *(optional, default `http://localhost:5173,http://127.0.0.1:5173`)*

> **Note:** Never commit `.env`. It is excluded by `.gitignore`.

### 2. Install dependencies

Backend:
```powershell
cd backend
py -3.13 -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
```
*(On first run, `pose_landmarker_heavy.task` (~30 MB) downloads automatically into `backend/models/` if absent.)*

Frontend:
```powershell
cd frontend
npm install
```

### 3. Run the app

Windows one-command launch:
```powershell
.\start.ps1
```

macOS / Linux:
```bash
./start.sh
```

Or run manually in two terminals:
```powershell
# Terminal 1 (Backend)
cd backend
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 (Frontend)
cd frontend
npm run dev
```

Open **http://localhost:5173** in your browser.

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
│       ├── App.tsx             # Upload flow, progress stepper, findings report & diff view
│       ├── components/
│       │   ├── VideoOverlayPlayer.tsx  # Synced <canvas> overlay + 1-click bar calibration
│       │   └── SkillEditor.tsx         # Rule cards, raw Markdown editor & heuristics table
│       ├── types.ts
│       └── index.css           # Daylight editorial styling
├── docs/
│   ├── BUILD_NOTE.md           # Architecture, time, cost estimates, trade-offs & limits
│   ├── AI_USAGE.md             # What was delegated, verified, and 3 real bugs caught & fixed
│   ├── EVIDENCE.md             # Verification on common sample + 45° difficult recording
│   └── evidence/               # Cropped/annotated before-and-after verification frames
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
