# AI Usage Account — RepCheck

## 1. What Was Delegated to AI

- Drafting the structured rulebook extraction (`skills/low_bar_squat.md`) from the 35-page reference document, including side-view assessability classification and explicit document gaps.
- Scaffolding the FastAPI backend (`main.py`, `vision.py`, `metrics.py`, `agent.py`, `skill_loader.py`, `config.py`) and React/TypeScript frontend (`App.tsx`, `VideoOverlayPlayer.tsx`, `SkillEditor.tsx`, `index.css`).
- Implementing the two-stage OpenCV barbell sleeve tracker, plate-occlusion cap, motion-consistency rejection check, and deterministic guardrail layer.
- Running verification scripts to extract annotated bottom/start frames for visual inspection.

## 2. What Was Inspected & Verified Directly

- **Citation accuracy vs. combined PDF pages:** Caught and corrected page-mapping offsets between combined PDF pages (4–38) and reference pages (1–35)—for example, ensuring `Figure 2-7` cites `Ref p. 12` (not `11`) and `Figure 2-20` cites `Ref p. 31` (not `30`).
- **MediaPipe 1.5.0 API compatibility:** Checked the installed wheel on Python 3.13 before writing `vision.py` and confirmed `mp.solutions` is absent (`has tasks: True, has solutions: False`), so the tracker targets `mp.tasks.vision.PoseLandmarker` (`RunningMode.VIDEO`) cleanly.
- **Visual overlay inspection on real frames:** Extracted and inspected actual annotated frames (`docs/evidence/*.jpg`) from **both** the common sample video (`TRvg083BrXY`) and a second independent 45° rear-quarter video (`2u8-SuPeAas`) rather than trusting printed confidence numbers.
- **Guardrail stress test:** Fed deliberately hallucinated LLM output (`Ref p. 99`, `meets_standard` on borderline depth, `meets_standard` on `KNEEOUT-01`, `does_not_meet_standard` on occluded `GAZE-01`) into `apply_guardrails()` and confirmed all 4 hallucinations were caught and overridden.

## 3. Meaningful Mistakes / Failures Caught and Corrected

### Catch #1 — MediaPipe hallucinated `0.999`–`1.00` visibility *behind* a solid black weight plate
- **What happened:** On `common_sample.mp4` (`F0`, `F63`, `F189`), the black bumper plate completely hid the lifter's face/head and shoulder—yet MediaPipe reported `ear: 0.999` and `shoulder: 1.00` and placed the shoulder landmark down on the underarm/plate rim.
- **Evidence:** See [`docs/evidence/common_v1_before_f0.jpg`](evidence/common_v1_before_f0.jpg) vs [`docs/evidence/common_v2_rep1_bottom_f63.jpg`](evidence/common_v2_rep1_bottom_f63.jpg).
- **Fix:** Added a geometric **plate-occlusion check** in `backend/vision.py` that caps visibility whenever upper-body/head landmarks fall inside the tracked circular weight plate (`ear/nose → 0.20 occluded`, `shoulder/elbow → 0.45 estimated`). On `common_sample.mp4`, `shoulder` now renders as a dashed amber **estimated** dot (`0.45 (plate)`), `ear` drops to `0.20 (occluded)`, and `GAZE-01` is forced to `cannot_assess`.

### Catch #2 — Auto bar detector snapped high & lost confidence on dark bumper plates
- **What happened:** First-pass `HoughCircles` snapped slightly above the barbell sleeve on `common_sample.mp4` (`F0`) and used a wide plate-sized CSRT box that dragged in background rack pixels, dropping tracking confidence to `0.55` (Rep 1) and `0.48` (Rep 2).
- **Fix:** Upgraded to a **two-stage detector** (outer plate circle → bright inner barbell sleeve/endcap refinement) with a tighter CSRT box. Re-running on `common_sample.mp4` locked **dead-center on the red-capped sleeve** ([`common_v2_after_f0.jpg`](evidence/common_v2_after_f0.jpg), [`common_v2_rep1_bottom_f63.jpg`](evidence/common_v2_rep1_bottom_f63.jpg)) and boosted average bar confidence from `0.787` to `0.829` (bottom frame from `0.55` → `0.74`).

### Catch #3 — `HoughCircles` locked onto a blank gray wall on a 45° angled clip (with `0.67` confidence!)
- **What happened:** On our second real YouTube clip (`2u8-SuPeAas`, a 45° rear-quarter angle where the plate appears elliptical), `HoughCircles` picked a circle on the **empty cinderblock wall** above the lifter's head, and OpenCV CSRT happily reported `0.67` confidence across the whole squat! Also, the camera angle (`shoulder_width_ratio = 0.426`) barely slipped under our initial `0.52` threshold.
- **Evidence:** See [`docs/evidence/hard_45deg_before_wall_lock_f0.jpg`](evidence/hard_45deg_before_wall_lock_f0.jpg) and [`docs/evidence/hard_45deg_bottom_f130.jpg`](evidence/hard_45deg_bottom_f130.jpg).
- **Fix:**
  1. Added a **vertical motion-consistency check**: if shoulders move meaningfully (`>8%` frame height) while the detected bar barely moves (`<35%` of shoulder travel), reject it explicitly as `rejected_static_background` (`avg_confidence = 0.0`) and ask the user to click the bar end to calibrate.
  2. Tightened `side_view_shoulder_width_ratio_max` from `0.52` → `0.40` (true side view measured `0.114` vs. angled view `0.426`), so angled recordings now display an explicit framing caveat.

### Catch #4 — Reasoning model (`openai/gpt-oss-120b`) silently truncated JSON at `max_tokens=3200`
- **What happened:** On our first live Groq run (`videoplayback.mp4`), `openai/gpt-oss-120b` spent completion tokens on internal reasoning, hit `max_tokens=3200` (`completion_tokens: 3200`), and emitted a JSON summary referencing all 14 criteria while returning **only 1 finding** (`DEPTH-01`).
- **Fix:** Set `max_tokens=12000`, added `reasoning_effort="low"` for reasoning models (`gpt-oss`, `qwen3`, `deepseek-r1`) with a safe fallback, checked `finish_reason == "length"`, and added a **completeness guardrail** in `apply_guardrails()` that backfills any omitted active rule as `cannot_assess` so rules can never disappear silently.
- **Verified result:** Re-assessing the exact same job returned `finish_reason: "stop"`, **all `14/14` findings**, `6724` prompt / `5615` completion tokens, `8954 ms` latency, and `0` overrides needed.

### Catch #5 — Multi-rep Groq `413` (8K TPM free tier) + live `GAZE-01` guardrail override
- **What happened:** On a **5-rep** upload (`videoplayback.mp4`, job `5a2aa0f13762`), our verbose payload + `max_tokens=12000` requested **`13,308` tokens** against Groq's free-tier `8,000 TPM` limit, triggering HTTP `413` and a misleading fallback banner (*"Configure GROQ_API_KEY"* even though the key was set).
- **Fix:**
  1. Routed static `not_assessable` / vision-gated rules directly from `skills/low_bar_squat.md` in Python (dynamically respecting edits to `side_view_status`).
  2. Switched to a **compact tuple JSON schema** (`r`, `id`, `v`, `m`, `e`, `f`, `u`) hydrated with canonical rule names and `Ref p. X` citations from `skills/low_bar_squat.md` (zero wasted repeated citation tokens, zero hallucinated page refs).
  3. Added dynamic `safe_max_tokens` budgeting (`<= 7,700` combined TPM), automatic Groq model fallback (`openai/gpt-oss-120b` → `openai/gpt-oss-20b` → `qwen/qwen3.8-27b`), and fixed fallback messaging for non-key errors.
- **Verified result (5-rep job `5a2aa0f13762`):** `finish_reason: "stop"`, **`42/42` findings**, **`2991` in / `2517` out (`5508` total)**, **`3.47s` latency**—AND our deterministic guardrail caught a **real live LLM hallucination**, overriding `GAZE-01` Rep 5 from `meets_standard` → `cannot_assess` because the head/ear was occluded.

## 4. Key Verification Prompt Pattern Used

Rather than asking *"does this look right?"*, verification scripts always exported **annotated source frames with numeric labels** (joint visibility, plate occlusion flag, bar confidence, shoulder ratio) so every claim could be checked visually against the raw pixels.
