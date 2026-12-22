# Build Note — RepCheck

## 1. Architecture Overview

RepCheck separates **measurement** (deterministic computer vision) from **judgment** (LLM applying the document-derived skill), followed by a **deterministic guardrail check**:

```text
Upload Video
  → ffmpeg H.264 prep (if needed)
  → MediaPipe Pose Landmarker Heavy (per-frame landmarks + visibility)
  → OpenCV Hough Plate + Inner Sleeve refinement + CSRT tracking + motion check
  → Plate-occlusion check (caps synthetic high visibility behind weight plate)
  → Python kinematics & rep segmentation (metrics.py)
  → Optional Groq vision snapshot check (start + bottom frame)
  → Groq LLM agent reading skills/low_bar_squat.md fresh from disk
  → Deterministic Guardrail Validator (citations, side-view rules, occlusion gating)
  → React + synced <canvas> overlay + clickable timestamp report
```

Tracking data (`tracking.json`) is cached per job so editing `skills/low_bar_squat.md` and clicking **Re-assess** skips video decoding/tracking and returns a **before/after verdict diff** in seconds.

## 2. Model & Tool Choices

| Layer | Choice | Why |
| :--- | :--- | :--- |
| Pose tracking | **MediaPipe Pose Landmarker Heavy** (`1.5.0`, Tasks API) | Free, local CPU inference (~10–25s per short clip), returns visibility/presence scores per joint. |
| Barbell tracking | **OpenCV Contrib CSRT + HoughCircles (2-stage) + template match** | Real bar tracking (never silently substitutes wrist/shoulder), runs on CPU, outputs frame-level confidence, supports 1-click user calibration. |
| Rulebook skill | **Plain Markdown (`skills/low_bar_squat.md`)** | Human-readable, inspectable, git-diffable, and directly editable inside the UI during a live review. |
| Agent LLM | **Groq API (OpenAI-compatible SDK, JSON mode)** | Sub-second to ~2s inference enables instant rule-edit re-assessment; dynamic `/models` discovery avoids brittle hardcoded model IDs. |
| Backend | **FastAPI + Uvicorn (Python 3.13)** | Clean async job status polling, range-serving MP4 video, small codebase (~4 core modules). |
| Frontend | **React 18 + TypeScript + Vite + handcrafted CSS** | Synced `<canvas>` vector overlays avoid slow ffmpeg video re-encoding, allow live layer toggles and focused criterion views, and keep bundle size tiny (~59 KB gzipped). |

## 3. Actual Time Spent

- Prototype implementation (architecture, skill extraction from Ref pp. 1–35, backend vision/metrics/agent, frontend UI, two-video visual verification, fixes, and docs): **~1–1.5 hours of interactive AI-assisted build** *(update this line with your total wall-clock time including personal code review, Groq key testing, and 15-minute demo prep before submitting)*.
- Scope stayed tightly inside the **4–6 hour timebox**: no auth, no DB, no cloud deployment queue, and no unnecessary multi-view 3D reconstruction.

## 4. Approximate Build & Per-Video Costs

- **Build-time infrastructure cost:** **\$0** (local Python/Node tooling, MediaPipe & OpenCV open-source, free-tier/local sample testing via `yt-dlp`).
- **Per-video runtime cost:**
  - MediaPipe + OpenCV + ffmpeg (local CPU): **\$0.00 / video**
  - Groq LLM assessment (`openai/gpt-oss-120b`, compact skill-hydrated JSON): measured **`2991` prompt / `2517` completion tokens (`5508` total)** and **`3.47s` latency** on a **5-rep video** (`42/42` findings, `finish_reason: "stop"`, fits cleanly inside Groq's `8,000 TPM` free developer tier!). Typically **~<\$0.01 / video** (or **\$0** on free tier). Live token counts, latency, and guardrail overrides appear in the UI header after every run.
  - Groq vision snapshot check: no vision model was exposed on the current Groq account (`vision_model: null`), so the app gracefully skipped it with an explicit disclosure rather than failing.
  - Re-assessing after a skill edit costs only the LLM text call (zero video re-processing).

## 5. Hosting / Launch Constraint

Submitted as a **reproducible local launch** (`start.ps1` / `start.sh`) because MediaPipe Heavy + OpenCV CSRT + `ffmpeg` run comfortably on local CPU without requiring a paid container host with persistent storage for uploaded videos and 30 MB model weights. A reviewer only needs Python, Node, and optionally a `GROQ_API_KEY` (works cleanly in transparent deterministic fallback mode even without a key).

## 6. Key Trade-Offs

1. **Synchronized `<canvas>` overlay instead of burned-in MP4:** Faster processing, crisp DPR-scaled lines, live toggles (`Skeleton`, `Bar Path`, `Midfoot Line`, `Back Angle`, `Depth Plane`), and focused overlays per finding. Trade-off: downloading a standalone annotated MP4 file is not included in this prototype.
2. **Anatomical hip center vs. literal shorts crease (`Ref p. 2`):** MediaPipe does not literally detect clothing folds. Rather than faking precision, RepCheck defines an explicit `depth_borderline_band_torso_pct` (`±4.5%` torso height) heuristic and marks borderline reps as `cannot_assess`.
3. **App heuristics separated from PDF rules:** The reference PDF gives almost no strict numeric tolerances (`"about 45°"`, `"straight vertical"`, `"just a little in front of toes"`). All numeric thresholds live exclusively in `backend/config.py` (`APP_HEURISTICS`) and are disclosed in the UI.
4. **Heuristic plate-occlusion cap:** Uses a circular plate radius estimate around the tracked bar end to cap MediaPipe's fake `~0.99` visibility scores for obscured heads/shoulders. Simple and effective on true side views with round plates; does not handle non-circular occlusion (e.g., squat rack uprights or spotter hands).

## 7. Known Limitations & What Remains Unfinished

- **Camera perspective foreshortening:** When the camera sits below bar height (as in `common_sample.mp4`), the near barbell sleeve projects slightly upward/angled at standing vs. bottom, introducing mild 2D drift bias.
- **No 2D calibration to real-world cm/inches:** Bar drift is reported honestly in `px` and `% of torso length`, never fabricated centimeters.
- **Angled / elliptical plates:** `HoughCircles` works best on strict side views; on 45° shots plates appear elliptical, so our motion-consistency check rejects background locks and prompts 1-click user calibration.
- **Unfinished / next with more time:**
  - Optional annotated MP4 export (`ffmpeg` burn-in).
  - Multi-video pairing (side view + front/rear view to assess `KNEEOUT-01`, `STANCE-01`, and `GRIP-01`).
  - Automatic unit tests for `metrics.py`, `skill_loader.py`, and `apply_guardrails` in CI.
  - Persistent calibration bounding-box refinement + tracking across heavy rack upright occlusion.
  - **Mocked / manual parts disclosure:** No results are mocked or pre-baked. Running a local sample invokes the exact same live pipeline as uploading a new file. Bar calibration is an optional manual 1-click fallback when auto-detect rejects clutter. Without `GROQ_API_KEY`, the app explicitly discloses **deterministic fallback mode** rather than pretending an LLM ran.
