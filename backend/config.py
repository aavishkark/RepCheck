from pathlib import Path
import os
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = REPO_ROOT / "skills"
SKILL_PATH = SKILLS_DIR / "low_bar_squat.md"
BACKEND_DIR = Path(__file__).resolve().parent
DATA_DIR = BACKEND_DIR / "data"
MODELS_DIR = BACKEND_DIR / "models"
SAMPLES_DIR = REPO_ROOT / "samples"

DATA_DIR.mkdir(parents=True, exist_ok=True)
MODELS_DIR.mkdir(parents=True, exist_ok=True)

load_dotenv(REPO_ROOT / ".env")

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
GROQ_TEXT_MODEL_OVERRIDE = os.getenv("GROQ_TEXT_MODEL", "").strip()
GROQ_VISION_MODEL_OVERRIDE = os.getenv("GROQ_VISION_MODEL", "").strip()

MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "100"))
MAX_VIDEO_SECONDS = int(os.getenv("MAX_VIDEO_SECONDS", "90"))
PORT = int(os.getenv("PORT", "8000"))
CORS_ORIGINS = [
    o.strip()
    for o in os.getenv(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if o.strip()
]

# ---------------------------------------------------------------------------
# App Tracking Heuristics (EXPLICITLY SEPARATE from the Reference PDF rules)
# ---------------------------------------------------------------------------
# The reference document (Ref pp. 1-35) defines visual concepts and approximate
# landmarks (e.g., "about 45 degrees", "straight vertical line over midfoot",
# "just a little in front of toes") WITHOUT strict numeric tolerances.
# The thresholds below are RepCheck engineering heuristics used strictly for
# tracking quality gating and uncalibrated 2D measurements.
APP_HEURISTICS = {
    "landmark_observed_visibility": {
        "value": 0.65,
        "unit": "score (0-1)",
        "note": "MediaPipe visibility >= 0.65 is treated as directly observed; 0.35-0.65 as estimated/uncertain; < 0.35 as occluded/hidden.",
    },
    "landmark_estimated_visibility": {
        "value": 0.35,
        "unit": "score (0-1)",
        "note": "Below 0.35, the landmark is dropped and gated to cannot_assess rather than guessed.",
    },
    "bar_confidence_min": {
        "value": 0.45,
        "unit": "score (0-1)",
        "note": "Minimum average barbell tracking confidence required to assess vertical bar path.",
    },
    "depth_borderline_band_torso_pct": {
        "value": 4.5,
        "unit": "% of torso length",
        "note": "Because MediaPipe tracks anatomical hip center rather than the shorts crease (Ref p. 2), reps within ±4.5% of torso height around parallel are flagged as borderline/cannot_assess.",
    },
    "bar_drift_warn_torso_pct": {
        "value": 12.0,
        "unit": "% of torso length",
        "note": "Uncalibrated 2D heuristic: horizontal bar drift above 12% of torso length suggests noticeable deviation from vertical.",
    },
    "bar_midfoot_offset_warn_torso_pct": {
        "value": 15.0,
        "unit": "% of torso length",
        "note": "Uncalibrated 2D heuristic: bar centroid offset from estimated midfoot (midpoint of heel and toe).",
    },
    "back_angle_vertical_warn_deg": {
        "value": 58.0,
        "unit": "degrees from floor",
        "note": "Reference PDF states 'about 45 degrees' (Ref p. 22) without strict bounds. Above 58° is flagged as notably upright / possible high-bar style.",
    },
    "back_angle_horizontal_warn_deg": {
        "value": 28.0,
        "unit": "degrees from floor",
        "note": "Below 28° from horizontal is flagged as unusually horizontal / potential flopping forward.",
    },
    "hip_drive_angle_drop_deg": {
        "value": 10.0,
        "unit": "degrees",
        "note": "If back angle becomes >10° more horizontal in early ascent (first 35%), hips may be rising faster than shoulders.",
    },
    "hip_drive_angle_rise_deg": {
        "value": 12.0,
        "unit": "degrees",
        "note": "If back angle becomes >12° more vertical in early ascent, chest may be lifting first instead of driving hips up.",
    },
    "bottom_pause_ms": {
        "value": 450,
        "unit": "milliseconds",
        "note": "Time spent within the lowest 8% of rep ROM. Above 450 ms suggests a pause rather than an immediate stretch-reflex rebound.",
    },
    "knee_past_toe_warn_torso_pct": {
        "value": 22.0,
        "unit": "% of torso length",
        "note": "PDF states 'just a little in front of your toes' (Ref p. 22) without a distance cutoff.",
    },
    "side_view_shoulder_width_ratio_max": {
        "value": 0.40,
        "unit": "shoulder_dx / torso_len",
        "note": "Heuristic camera-angle check: true side view measured ~0.10 on the common sample; above 0.40 flags an angled/45°/front/rear view where side-view depth and bar path are less reliable.",
    },
    "min_rep_rom_torso_pct": {
        "value": 28.0,
        "unit": "% of torso length",
        "note": "Minimum vertical hip displacement to count as a squat rep (ignores walkout shifts).",
    },
}


def hval(key: str) -> float:
    return float(APP_HEURISTICS[key]["value"])
