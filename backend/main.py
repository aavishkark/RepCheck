from __future__ import annotations

import json
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from agent import diff_reports, discover_models, run_assessment_agent, run_vision_sanity_check
from config import (
    APP_HEURISTICS,
    CORS_ORIGINS,
    DATA_DIR,
    MAX_UPLOAD_MB,
    MAX_VIDEO_SECONDS,
    SAMPLES_DIR,
    SKILL_PATH,
)
from metrics import analyze_movement
from skill_loader import load_skill, save_skill
from vision import (
    find_ffmpeg,
    prepare_browser_video,
    probe_video_info,
    process_video_tracking,
)

# Keep an immutable default snapshot of the initial skill for one-click reset
DEFAULT_SKILL_SNAPSHOT = SKILL_PATH.read_text(encoding="utf-8") if SKILL_PATH.exists() else ""

ALLOWED_EXTENSIONS = {".mp4", ".mov", ".webm", ".m4v", ".avi", ".mkv"}

app = FastAPI(title="RepCheck API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory job status tracker (artifacts persisted on disk under backend/data/<job_id>/)
_JOBS_LOCK = threading.Lock()
_JOBS: dict[str, dict[str, Any]] = {}


def _job_dir(job_id: str) -> Path:
    if not job_id.replace("-", "").isalnum():
        raise HTTPException(status_code=400, detail="Invalid job ID.")
    return DATA_DIR / job_id


def _set_job_state(job_id: str, status: str, stage: str, message: str, error: str | None = None) -> None:
    with _JOBS_LOCK:
        _JOBS[job_id] = {
            "job_id": job_id,
            "status": status,
            "stage": stage,
            "message": message,
            "error": error,
            "updated_at": time.time(),
        }


def _persist_job_result(job_id: str, result: dict[str, Any]) -> None:
    jdir = _job_dir(job_id)
    jdir.mkdir(parents=True, exist_ok=True)
    (jdir / "result.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")


def _load_job_result(job_id: str) -> dict[str, Any]:
    path = _job_dir(job_id) / "result.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Analysis job not found.")
    return json.loads(path.read_text(encoding="utf-8"))


def _run_pipeline(
    job_id: str,
    raw_video_path: Path,
    original_filename: str,
    bar_seed: dict[str, Any] | None = None,
) -> None:
    t_start = time.perf_counter()
    jdir = _job_dir(job_id)
    try:
        _set_job_state(job_id, "processing", "validating", "Checking video format and duration...")
        info = probe_video_info(raw_video_path)
        if info["duration_sec"] > MAX_VIDEO_SECONDS:
            raise ValueError(
                f"Video is {info['duration_sec']:.1f}s long (limit: {MAX_VIDEO_SECONDS}s). Trim to a single set and try again."
            )

        _set_job_state(job_id, "processing", "preparing", "Preparing browser-playable video...")
        playable_path, was_transcoded = prepare_browser_video(raw_video_path, jdir / "video.mp4")

        def progress_cb(stage: str, msg: str) -> None:
            _set_job_state(job_id, "processing", stage, msg)

        tracking = process_video_tracking(playable_path, bar_seed=bar_seed, progress_cb=progress_cb)

        _set_job_state(job_id, "processing", "measuring", "Detecting reps and computing angles...")
        analysis = analyze_movement(
            frames=tracking["frames"],
            width=tracking["video_info"]["width"],
            height=tracking["video_info"]["height"],
            fps=tracking["video_info"]["eff_fps"],
            bar_track_meta=tracking["bar_track_meta"],
        )

        # Save tracking cache so live skill edits re-assess in ~1-2s!
        tracking_cache = {
            "video_info": tracking["video_info"],
            "frames": tracking["frames"],
            "bar_track_meta": tracking["bar_track_meta"],
            "analysis": analysis,
            "original_filename": original_filename,
            "was_transcoded": was_transcoded,
            "video_path": str(playable_path),
        }
        (jdir / "tracking.json").write_text(json.dumps(tracking_cache, ensure_ascii=False), encoding="utf-8")

        _set_job_state(job_id, "processing", "vision_check", "Inspecting bottom snapshot for occlusion & rack...")
        models = discover_models()
        vision_check = run_vision_sanity_check(
            playable_path, analysis, tracking["frames"], models.get("vision_model")
        )
        (jdir / "vision_check.json").write_text(json.dumps(vision_check, ensure_ascii=False), encoding="utf-8")

        _set_job_state(job_id, "processing", "assessing", "Assessing reps against skills/low_bar_squat.md...")
        skill = load_skill()
        report, agent_meta = run_assessment_agent(skill, analysis, vision_check)

        total_ms = int((time.perf_counter() - t_start) * 1000)
        result = {
            "job_id": job_id,
            "original_filename": original_filename,
            "was_transcoded": was_transcoded,
            "video_url": f"/api/jobs/{job_id}/video",
            "video_info": tracking["video_info"],
            "bar_track_meta": tracking["bar_track_meta"],
            "skill_meta": {
                "skill_id": skill["meta"].get("skill_id"),
                "title": skill["meta"].get("title"),
                "skill_hash": skill["skill_hash"],
                "active_rule_count": len(skill["active_rules"]),
                "total_rule_count": len(skill["rules"]),
            },
            "app_heuristics": APP_HEURISTICS,
            "analysis": analysis,
            "vision_check": vision_check,
            "report": report,
            "agent_meta": agent_meta,
            "total_pipeline_ms": total_ms,
            "frames": tracking["frames"],
            "rulebook_diff": [],
        }
        _persist_job_result(job_id, result)
        _set_job_state(job_id, "completed", "done", "Analysis ready.")
    except Exception as exc:
        _set_job_state(job_id, "failed", "error", str(exc), error=str(exc))


class SkillUpdatePayload(BaseModel):
    raw_markdown: str


class BarCalibratePayload(BaseModel):
    x: float
    y: float
    frame_index: int = 0
    radius_frac: float = 0.07


@app.get("/api/health")
def health() -> dict[str, Any]:
    skill = load_skill()
    models = discover_models()
    return {
        "status": "ok",
        "app": "RepCheck",
        "groq_configured": models["configured"],
        "text_model": models["text_model"],
        "vision_model": models["vision_model"],
        "ffmpeg_available": find_ffmpeg() is not None,
        "skill_hash": skill["skill_hash"],
        "active_rules": len(skill["active_rules"]),
        "max_upload_mb": MAX_UPLOAD_MB,
        "max_video_seconds": MAX_VIDEO_SECONDS,
    }


@app.get("/api/skill")
def get_skill() -> dict[str, Any]:
    skill = load_skill()
    return {
        "skill_hash": skill["skill_hash"],
        "meta": skill["meta"],
        "raw_markdown": skill["raw_markdown"],
        "rules": skill["rules"],
        "active_rule_count": len(skill["active_rules"]),
        "valid_cited_pages": skill["valid_cited_pages"],
        "app_heuristics": APP_HEURISTICS,
    }


@app.put("/api/skill")
def update_skill(payload: SkillUpdatePayload) -> dict[str, Any]:
    try:
        updated = save_skill(payload.raw_markdown)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "skill_hash": updated["skill_hash"],
        "meta": updated["meta"],
        "rules": updated["rules"],
        "active_rule_count": len(updated["active_rules"]),
        "valid_cited_pages": updated["valid_cited_pages"],
    }


@app.post("/api/skill/reset")
def reset_skill() -> dict[str, Any]:
    if not DEFAULT_SKILL_SNAPSHOT:
        raise HTTPException(status_code=500, detail="Default skill backup unavailable.")
    updated = save_skill(DEFAULT_SKILL_SNAPSHOT)
    return {
        "skill_hash": updated["skill_hash"],
        "raw_markdown": updated["raw_markdown"],
        "rules": updated["rules"],
        "active_rule_count": len(updated["active_rules"]),
    }


@app.get("/api/samples")
def list_samples() -> dict[str, Any]:
    items = []
    if SAMPLES_DIR.exists():
        for p in sorted(SAMPLES_DIR.iterdir()):
            if p.is_file() and p.suffix.lower() in ALLOWED_EXTENSIONS:
                label = p.stem.replace("_", " ").title()
                if "common" in p.stem.lower():
                    label = "Common Sample Squat (Assignment Reference Video)"
                items.append(
                    {
                        "filename": p.name,
                        "label": label,
                        "size_mb": round(p.stat().st_size / (1024 * 1024), 2),
                    }
                )
    return {"samples": items}


@app.post("/api/analyze")
async def analyze_upload(file: UploadFile = File(...)) -> dict[str, Any]:
    filename = file.filename or "upload.mp4"
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported format '{ext}'. Supported formats: {', '.join(sorted(ALLOWED_EXTENSIONS))}.",
        )

    job_id = uuid.uuid4().hex[:12]
    jdir = _job_dir(job_id)
    jdir.mkdir(parents=True, exist_ok=True)
    raw_path = jdir / f"upload{ext}"

    total_bytes = 0
    max_bytes = MAX_UPLOAD_MB * 1024 * 1024
    with raw_path.open("wb") as out:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            total_bytes += len(chunk)
            if total_bytes > max_bytes:
                shutil.rmtree(jdir, ignore_errors=True)
                raise HTTPException(
                    status_code=413,
                    detail=f"File exceeds {MAX_UPLOAD_MB} MB limit.",
                )
            out.write(chunk)

    if total_bytes < 1024:
        shutil.rmtree(jdir, ignore_errors=True)
        raise HTTPException(status_code=400, detail="Uploaded file appears empty.")

    _set_job_state(job_id, "queued", "queued", "Upload complete. Starting analysis...")
    t = threading.Thread(
        target=_run_pipeline, args=(job_id, raw_path, filename, None), daemon=True
    )
    t.start()
    return {"job_id": job_id, "status": "queued"}


@app.post("/api/analyze-sample/{filename}")
def analyze_sample(filename: str) -> dict[str, Any]:
    safe_name = Path(filename).name
    sample_path = SAMPLES_DIR / safe_name
    if not sample_path.exists() or not sample_path.is_file():
        raise HTTPException(status_code=404, detail="Sample video not found.")
    job_id = uuid.uuid4().hex[:12]
    jdir = _job_dir(job_id)
    jdir.mkdir(parents=True, exist_ok=True)
    raw_copy = jdir / f"upload{sample_path.suffix.lower()}"
    shutil.copy2(sample_path, raw_copy)

    _set_job_state(job_id, "queued", "queued", "Starting live pipeline on sample video...")
    t = threading.Thread(
        target=_run_pipeline, args=(job_id, raw_copy, safe_name, None), daemon=True
    )
    t.start()
    return {"job_id": job_id, "status": "queued"}


@app.get("/api/jobs/{job_id}/status")
def get_job_status(job_id: str) -> dict[str, Any]:
    with _JOBS_LOCK:
        st = _JOBS.get(job_id)
    if st:
        return st
    if (_job_dir(job_id) / "result.json").exists():
        return {"job_id": job_id, "status": "completed", "stage": "done", "message": "Analysis ready.", "error": None}
    raise HTTPException(status_code=404, detail="Job not found.")


@app.get("/api/jobs/{job_id}")
def get_job_result(job_id: str) -> dict[str, Any]:
    return _load_job_result(job_id)


@app.post("/api/jobs/{job_id}/reassess")
def reassess_job(job_id: str) -> dict[str, Any]:
    """
    Re-run ONLY the AI rulebook agent against the freshly loaded skills/low_bar_squat.md
    using cached tracking data (~1-2s on Groq!), returning a before/after diff.
    """
    jdir = _job_dir(job_id)
    tracking_path = jdir / "tracking.json"
    if not tracking_path.exists():
        raise HTTPException(status_code=404, detail="Cached tracking data not found for this job.")

    prev_result = _load_job_result(job_id)
    tracking_cache = json.loads(tracking_path.read_text(encoding="utf-8"))
    vc_path = jdir / "vision_check.json"
    vision_check = (
        json.loads(vc_path.read_text(encoding="utf-8")) if vc_path.exists() else {"ran": False}
    )

    skill = load_skill()
    new_report, agent_meta = run_assessment_agent(skill, tracking_cache["analysis"], vision_check)
    changes = diff_reports(prev_result.get("report", {}), new_report)

    prev_result["skill_meta"] = {
        "skill_id": skill["meta"].get("skill_id"),
        "title": skill["meta"].get("title"),
        "skill_hash": skill["skill_hash"],
        "previous_skill_hash": prev_result.get("skill_meta", {}).get("skill_hash"),
        "active_rule_count": len(skill["active_rules"]),
        "total_rule_count": len(skill["rules"]),
    }
    prev_result["report"] = new_report
    prev_result["agent_meta"] = agent_meta
    prev_result["rulebook_diff"] = changes
    _persist_job_result(job_id, prev_result)
    return prev_result


@app.post("/api/jobs/{job_id}/retrack-bar")
def retrack_bar(job_id: str, payload: BarCalibratePayload) -> dict[str, Any]:
    """1-click human-in-the-loop barbell calibration: re-track bar & re-assess."""
    jdir = _job_dir(job_id)
    video_path = jdir / "video.mp4"
    if not video_path.exists():
        # Check upload fallback
        candidates = list(jdir.glob("upload.*"))
        if not candidates:
            raise HTTPException(status_code=404, detail="Video file not found for this job.")
        video_path = candidates[0]

    prev = _load_job_result(job_id)
    seed = {
        "x": max(0.0, min(1.0, payload.x)),
        "y": max(0.0, min(1.0, payload.y)),
        "frame_index": max(0, payload.frame_index),
        "radius_frac": max(0.03, min(0.18, payload.radius_frac)),
    }

    tracking = process_video_tracking(video_path, bar_seed=seed)
    analysis = analyze_movement(
        frames=tracking["frames"],
        width=tracking["video_info"]["width"],
        height=tracking["video_info"]["height"],
        fps=tracking["video_info"]["eff_fps"],
        bar_track_meta=tracking["bar_track_meta"],
    )
    tracking_cache = {
        "video_info": tracking["video_info"],
        "frames": tracking["frames"],
        "bar_track_meta": tracking["bar_track_meta"],
        "analysis": analysis,
        "original_filename": prev.get("original_filename", "video.mp4"),
        "was_transcoded": prev.get("was_transcoded", False),
        "video_path": str(video_path),
    }
    (jdir / "tracking.json").write_text(json.dumps(tracking_cache, ensure_ascii=False), encoding="utf-8")

    vc_path = jdir / "vision_check.json"
    vision_check = (
        json.loads(vc_path.read_text(encoding="utf-8")) if vc_path.exists() else {"ran": False}
    )
    skill = load_skill()
    report, agent_meta = run_assessment_agent(skill, analysis, vision_check)
    changes = diff_reports(prev.get("report", {}), report)

    result = {
        **prev,
        "video_info": tracking["video_info"],
        "bar_track_meta": tracking["bar_track_meta"],
        "analysis": analysis,
        "report": report,
        "agent_meta": agent_meta,
        "frames": tracking["frames"],
        "rulebook_diff": changes,
        "skill_meta": {
            "skill_id": skill["meta"].get("skill_id"),
            "title": skill["meta"].get("title"),
            "skill_hash": skill["skill_hash"],
            "active_rule_count": len(skill["active_rules"]),
            "total_rule_count": len(skill["rules"]),
        },
    }
    _persist_job_result(job_id, result)
    return result


@app.get("/api/jobs/{job_id}/video")
def get_job_video(job_id: str):
    jdir = _job_dir(job_id)
    vpath = jdir / "video.mp4"
    if not vpath.exists():
        cands = list(jdir.glob("upload.*"))
        if not cands:
            raise HTTPException(status_code=404, detail="Video not found.")
        vpath = cands[0]
    return FileResponse(path=str(vpath), media_type="video/mp4")
