from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

import httpx
from openai import OpenAI

from config import (
    APP_HEURISTICS,
    GROQ_API_KEY,
    GROQ_BASE_URL,
    GROQ_TEXT_MODEL_OVERRIDE,
    GROQ_VISION_MODEL_OVERRIDE,
    hval,
)
from vision import frame_jpeg_base64

_CACHED_MODELS: list[str] | None = None

PREFERRED_TEXT_MODELS = [
    "llama-3.3-70b-versatile",
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "qwen/qwen3.8-27b",
    "meta-llama/llama-4-maverick-17b-128e-instruct",
    "meta-llama/llama-4-scout-17b-16e-instruct",
    "qwen/qwen3-32b",
    "llama-3.1-70b-versatile",
    "llama-3.1-8b-instant",
]

PREFERRED_VISION_MODELS = [
    "meta-llama/llama-4-scout-17b-16e-instruct",
    "meta-llama/llama-4-maverick-17b-128e-instruct",
    "llama-3.2-90b-vision-preview",
    "llama-3.2-11b-vision-preview",
]


def _get_api_key() -> str:
    # Re-read dynamically in case .env was added after startup
    import os
    from dotenv import load_dotenv
    from config import REPO_ROOT

    load_dotenv(REPO_ROOT / ".env", override=True)
    return os.getenv("GROQ_API_KEY", GROQ_API_KEY).strip()


def discover_models(force_refresh: bool = False) -> dict[str, Any]:
    global _CACHED_MODELS
    api_key = _get_api_key()
    if not api_key:
        return {"text_model": None, "vision_model": None, "available": [], "configured": False}

    if _CACHED_MODELS is None or force_refresh:
        try:
            r = httpx.get(
                f"{GROQ_BASE_URL}/models",
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=15.0,
            )
            r.raise_for_status()
            data = r.json().get("data", [])
            _CACHED_MODELS = [m["id"] for m in data if isinstance(m, dict) and "id" in m]
        except Exception:
            _CACHED_MODELS = []

    avail = _CACHED_MODELS or []
    avail_set = set(avail)

    text_model = GROQ_TEXT_MODEL_OVERRIDE or None
    if not text_model:
        for m in PREFERRED_TEXT_MODELS:
            if m in avail_set:
                text_model = m
                break
        if not text_model:
            # Avoid whisper/tts/guard models
            for m in avail:
                ml = m.lower()
                if not any(x in ml for x in ("whisper", "tts", "guard", "orpheus", "embed", "playai")):
                    text_model = m
                    break
        if not text_model:
            text_model = "llama-3.3-70b-versatile"

    vision_model = GROQ_VISION_MODEL_OVERRIDE or None
    if not vision_model:
        for m in PREFERRED_VISION_MODELS:
            if m in avail_set:
                vision_model = m
                break
        if not vision_model:
            for m in avail:
                ml = m.lower()
                if "vision" in ml or "llama-4" in ml:
                    vision_model = m
                    break

    return {
        "configured": True,
        "text_model": text_model,
        "vision_model": vision_model,
        "available": avail,
    }


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if m:
            return json.loads(m.group(0))
        raise


def run_vision_sanity_check(
    video_path: Path,
    analysis: dict[str, Any],
    frames: list[dict[str, Any]],
    vision_model: str | None,
) -> dict[str, Any]:
    """Optional visual check on bottom snapshot + start snapshot using Groq vision."""
    api_key = _get_api_key()
    if not api_key or not vision_model or not frames:
        return {"ran": False, "reason": "No vision model configured or video empty."}

    reps = analysis.get("reps", [])
    pick_frames = [0]
    if reps:
        pick_frames.append(reps[0]["bottom_frame"])
    else:
        pick_frames.append(len(frames) // 2)
    pick_frames = list(dict.fromkeys(pick_frames))

    content: list[dict[str, Any]] = [
        {
            "type": "text",
            "text": (
                "Inspect these squat video snapshots (start frame and bottom/mid frame). "
                "Report ONLY what is unambiguously visible. If blocked by weight plates or unclear, choose 'unclear'. "
                "Return strict JSON with keys: "
                "plate_occluding_hip (true|false|'unclear'), "
                "rack_visible (true|false|'unclear'), "
                "unrack_or_rerack_visible (true|false|'unclear'), "
                "bar_position_visual ('low_bar'|'high_bar'|'front_squat'|'bodyweight'|'unclear'), "
                "spine_rounding_visual ('neutral'|'rounded'|'unclear'), "
                "head_gaze_visual ('looking_down'|'neutral'|'looking_up'|'unclear'), "
                "camera_view_visual ('side'|'angled_45'|'front_or_rear'|'unclear'), "
                "visual_notes (short 1-2 sentence factual note)."
            ),
        }
    ]
    for fidx in pick_frames:
        orig_idx = frames[min(fidx, len(frames) - 1)]["orig_frame_index"]
        b64 = frame_jpeg_base64(video_path, orig_idx, max_width=640)
        content.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
            }
        )

    client = OpenAI(api_key=api_key, base_url=GROQ_BASE_URL)
    t0 = time.perf_counter()
    try:
        resp = client.chat.completions.create(
            model=vision_model,
            messages=[{"role": "user", "content": content}],
            response_format={"type": "json_object"},
            temperature=0.0,
            max_tokens=350,
        )
        latency_ms = int((time.perf_counter() - t0) * 1000)
        parsed = _extract_json(resp.choices[0].message.content or "{}")
        usage = {
            "prompt_tokens": getattr(resp.usage, "prompt_tokens", 0) or 0,
            "completion_tokens": getattr(resp.usage, "completion_tokens", 0) or 0,
        }
        return {
            "ran": True,
            "model": vision_model,
            "frames_inspected": pick_frames,
            "latency_ms": latency_ms,
            "usage": usage,
            "observations": parsed,
        }
    except Exception as exc:
        return {"ran": False, "model": vision_model, "reason": f"Vision check skipped: {exc}"}


def _validate_citations(source_ref: str, valid_pages: set[int]) -> tuple[str, bool]:
    """Ensure every cited 'Ref p. X' actually exists in the parsed skill document."""
    bad = False
    for p_start, p_end in re.findall(r"Ref\s+pp?\.\s*(\d+)(?:\s*-\s*(\d+))?", source_ref or ""):
        s = int(p_start)
        e = int(p_end) if p_end else s
        for p in range(s, e + 1):
            if p not in valid_pages:
                bad = True
    return source_ref, bad


def _build_deterministic_fallback_report(
    skill: dict[str, Any],
    analysis: dict[str, Any],
    vision_check: dict[str, Any],
    reason: str,
) -> dict[str, Any]:
    """
    Safe honest fallback if GROQ_API_KEY is missing or API call fails.
    Disclosed clearly as fallback mode (no faked LLM prose!).
    """
    findings: list[dict[str, Any]] = []
    reps = analysis.get("reps", [])
    active_rules = skill["active_rules"]
    vis_obs = vision_check.get("observations", {}) if vision_check.get("ran") else {}

    for rule in active_rules:
        rid = rule["id"]
        sv = rule.get("side_view_status", "not_assessable")
        if sv == "not_assessable" or not reps:
            findings.append(
                {
                    "rep_number": None,
                    "criterion_id": rid,
                    "criterion_name": rule.get("name", rid),
                    "source_ref": rule.get("source", ""),
                    "verdict": "cannot_assess",
                    "timestamp_sec": None,
                    "frame_index": None,
                    "measurement": "Not assessable from side view" if sv == "not_assessable" else "No complete reps detected",
                    "explanation": rule.get("document_gaps", "Cannot assess reliably from this video."),
                    "actionable_feedback": rule.get("coaching_cues", ""),
                    "uncertainty": reason,
                }
            )
            continue

        for rep in reps:
            m = rep["measurements"]
            v = rep["visibility"]
            verdict = "cannot_assess"
            meas = "Insufficient tracking evidence"
            expl = rule.get("document_gaps", "")
            unc = f"Fallback rule evaluation ({reason})."

            if rid == "DEPTH-01":
                if m["depth_preliminary"] == "below_parallel":
                    verdict = "meets_standard"
                    meas = f"Hip {m['hip_below_knee_torso_pct']:+.1f}% torso len below knee ({m['hip_below_knee_px']:+.1f}px)"
                    expl = "Tracked hip center dropped clearly below the knee level at the bottom."
                elif m["depth_preliminary"] == "above_parallel":
                    verdict = "does_not_meet_standard"
                    meas = f"Hip {m['hip_below_knee_torso_pct']:+.1f}% torso len vs knee ({m['hip_below_knee_px']:+.1f}px)"
                    expl = "Tracked hip center remained above knee level at the lowest frame."
                elif m["depth_preliminary"] == "borderline":
                    verdict = "cannot_assess"
                    meas = f"Hip {m['hip_below_knee_torso_pct']:+.1f}% torso len vs knee (borderline)"
                    expl = "Within RepCheck's ±4.5% torso-length borderline heuristic; MediaPipe estimates hip center rather than shorts crease (Ref p. 2)."
            elif rid == "BARPATH-01" and m["bar_horizontal_drift_torso_pct"] is not None:
                drift = m["bar_horizontal_drift_torso_pct"]
                if v["bar_confidence"] >= hval("bar_confidence_min"):
                    meas = f"Horizontal drift {drift:.1f}% torso len ({m['bar_horizontal_drift_px']:.0f}px), bias: {m['bar_direction_bias'] or 'n/a'}"
                    if drift <= hval("bar_drift_warn_torso_pct"):
                        verdict = "meets_standard"
                        expl = "Bar path stayed relatively vertical (app heuristic: <=12% torso length)."
                    else:
                        verdict = "does_not_meet_standard"
                        expl = "Bar drifted horizontally beyond RepCheck's 12% torso-length heuristic (PDF specifies straight vertical without a numeric tolerance)."
            elif rid == "BACKANGLE-01" and m["back_angle_bottom_deg"] is not None:
                ang = m["back_angle_bottom_deg"]
                meas = f"{ang:.1f}° from horizontal at bottom"
                if ang > hval("back_angle_vertical_warn_deg"):
                    verdict = "does_not_meet_standard"
                    expl = "Torso is notably more upright than the low-bar ~45° target (Ref p. 22)."
                elif ang < hval("back_angle_horizontal_warn_deg"):
                    verdict = "does_not_meet_standard"
                    expl = "Torso is unusually horizontal relative to the low-bar ~45° landmark."
                else:
                    verdict = "meets_standard"
                    expl = "Bottom back angle sits reasonably near the ~45° low-bar landmark."
            elif rid == "REBOUND-01":
                dwell = m["bottom_dwell_ms"]
                meas = f"{dwell} ms within bottom 8% of ROM"
                if dwell <= hval("bottom_pause_ms"):
                    verdict = "meets_standard"
                    expl = "No prolonged pause detected at the bottom (app heuristic: <=450 ms)."
                else:
                    verdict = "does_not_meet_standard"
                    expl = "Extended bottom dwell exceeded RepCheck's 450 ms pause heuristic."
            elif rid == "SETUP-RACK-01" and vis_obs.get("rack_visible") is False:
                meas = "Rack not visible in frame"
                expl = "Unrack/re-rack setup cannot be checked because the rack is not in view."

            findings.append(
                {
                    "rep_number": rep["rep_number"],
                    "criterion_id": rid,
                    "criterion_name": rule.get("name", rid),
                    "source_ref": rule.get("source", ""),
                    "verdict": verdict,
                    "timestamp_sec": rep["bottom_sec"],
                    "frame_index": rep["bottom_frame"],
                    "measurement": meas,
                    "explanation": expl,
                    "actionable_feedback": rule.get("coaching_cues", ""),
                    "uncertainty": unc,
                }
            )

    is_missing_key = "not set" in reason.lower() or "api_key" in reason.lower()
    priority_msg = (
        "Configure GROQ_API_KEY in .env to enable full document-grounded AI agent coaching."
        if is_missing_key
        else "AI synthesis was temporarily unavailable—wait ~60s and click 'Re-assess with current skill' for full LLM coaching."
    )
    return {
        "overall_summary": (
            f"Detected {len(reps)} rep(s) with video usability rated '{analysis['video_usability']}'. "
            f"LLM synthesis skipped ({reason}); deterministic tracking-gated fallback results shown."
        ),
        "top_priority_cue": priority_msg,
        "priority_source_ref": "Ref p. 1-35",
        "style_context_note": analysis.get("style_warning") or "",
        "findings": findings,
        "side_view_limitations": [
            r.get("name", r["id"])
            for r in active_rules
            if r.get("side_view_status") == "not_assessable"
        ],
    }


def apply_guardrails(
    report: dict[str, Any],
    skill: dict[str, Any],
    analysis: dict[str, Any],
    vision_check: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """
    Deterministic verification layer AFTER the LLM responds.
    Catches hallucinated citations, enforces side-view blind spots, and forces
    cannot_assess whenever landmark tracking or plate occlusion compromises evidence.
    """
    active_by_id = {r["id"]: r for r in skill["active_rules"]}
    valid_pages = set(skill["valid_cited_pages"])
    reps_by_num = {r["rep_number"]: r for r in analysis.get("reps", [])}
    vis_obs = vision_check.get("observations", {}) if vision_check.get("ran") else {}
    overrides: list[dict[str, str]] = []

    clean_findings: list[dict[str, Any]] = []
    for f in report.get("findings", []):
        cid = str(f.get("criterion_id", "")).strip()
        if cid not in active_by_id:
            overrides.append(
                {
                    "criterion_id": cid or "UNKNOWN",
                    "rep": str(f.get("rep_number")),
                    "action": "dropped",
                    "reason": "Rule is inactive or not present in skills/low_bar_squat.md.",
                }
            )
            continue

        rule = active_by_id[cid]
        # 1. Verify citation pages
        src_ref, bad_cite = _validate_citations(str(f.get("source_ref", "")), valid_pages)
        if bad_cite or not src_ref.strip():
            f["source_ref"] = rule.get("source", "")
            overrides.append(
                {
                    "criterion_id": cid,
                    "rep": str(f.get("rep_number")),
                    "action": "citation_corrected",
                    "reason": "Replaced out-of-range or missing citation with canonical skill source.",
                }
            )

        # Normalize verdict enum
        verdict = str(f.get("verdict", "cannot_assess")).strip().lower()
        if verdict not in ("meets_standard", "does_not_meet_standard", "cannot_assess"):
            verdict = "cannot_assess"
        f["verdict"] = verdict
        f["criterion_name"] = rule.get("name", cid)

        # 2. Force cannot_assess for unassessable side-view rules
        if rule.get("side_view_status") == "not_assessable" and f["verdict"] != "cannot_assess":
            overrides.append(
                {
                    "criterion_id": cid,
                    "rep": str(f.get("rep_number")),
                    "action": "forced_cannot_assess",
                    "reason": f"LLM returned '{f['verdict']}', but skill marks {cid} as not_assessable from side view.",
                }
            )
            f["verdict"] = "cannot_assess"

        # 3. Force cannot_assess if video usability is unsuitable or hip/knee/bar occluded
        rep_num = f.get("rep_number")
        rep = reps_by_num.get(rep_num) if rep_num is not None else None
        if f["verdict"] != "cannot_assess" and rep is not None:
            v = rep["visibility"]
            m = rep["measurements"]
            force_reason = None
            if analysis["video_usability"] == "unsuitable":
                force_reason = "Video framing/pose quality rated unsuitable."
            elif cid == "DEPTH-01":
                if v["hip_status"] == "occluded" or v["knee_status"] == "occluded":
                    force_reason = f"Hip ({v['hip']:.2f}) or knee ({v['knee']:.2f}) visibility below threshold."
                elif m["depth_preliminary"] in ("cannot_assess", "borderline"):
                    force_reason = (
                        "Depth falls inside RepCheck's borderline heuristic band (±4.5% torso length) "
                        "or relies on estimated landmarks; hip center ≠ shorts crease (Ref p. 2)."
                    )
                elif vis_obs.get("plate_occluding_hip") is True:
                    force_reason = "Vision check detected the weight plate occluding the hip area."
            elif cid == "BARPATH-01":
                if v["bar_confidence"] < hval("bar_confidence_min") or m["bar_horizontal_drift_torso_pct"] is None:
                    force_reason = f"Barbell tracking confidence ({v['bar_confidence']:.2f}) below threshold ({hval('bar_confidence_min'):.2f})."
            elif cid in ("BACKANGLE-01", "HIPDRIVE-01"):
                if v["shoulder_status"] == "occluded" or v["hip_status"] == "occluded":
                    force_reason = f"Shoulder ({v['shoulder']:.2f}) or hip ({v['hip']:.2f}) visibility too low."
                elif cid == "HIPDRIVE-01" and m["back_angle_change_early_ascent_deg"] is None:
                    force_reason = "Early-ascent torso angle change unavailable."
            elif cid == "KNEEPOS-01":
                if v["knee_status"] == "occluded" or v["foot_status"] == "occluded" or m["knee_past_toe_torso_pct"] is None:
                    force_reason = "Knee or foot visibility too low to compare horizontal position."
            elif cid == "GAZE-01":
                if v["ear_status"] == "occluded" or m["head_tilt_proxy_deg"] is None:
                    force_reason = "Head/ear occluded—cannot estimate head tilt proxy."
            elif cid == "SPINE-01":
                if vis_obs.get("spine_rounding_visual") in (None, "unclear"):
                    force_reason = "2D pose lines cannot detect spine rounding; vision check was unclear/unavailable."
            elif cid == "BARPLACE-01":
                if vis_obs.get("bar_position_visual") in (None, "unclear", "bodyweight"):
                    force_reason = "Bar contact on scapular spine is not clearly visible from side view."
            elif cid == "SETUP-RACK-01":
                if vis_obs.get("rack_visible") is not True or vis_obs.get("unrack_or_rerack_visible") is not True:
                    force_reason = "Rack and walkout/re-rack sequence were not clearly confirmed in the video."

            if force_reason:
                overrides.append(
                    {
                        "criterion_id": cid,
                        "rep": str(rep_num),
                        "action": "forced_cannot_assess",
                        "reason": f"Overrode LLM '{f['verdict']}' → cannot_assess: {force_reason}",
                    }
                )
                f["verdict"] = "cannot_assess"
                prev_unc = str(f.get("uncertainty", "")).strip()
                f["uncertainty"] = (
                    f"{prev_unc} [Guardrail override: {force_reason}]".strip()
                    if prev_unc
                    else f"Guardrail override: {force_reason}"
                )

        # Anchor valid frame/timestamp if missing for rep-scoped findings
        if rep is not None:
            if f.get("frame_index") is None:
                f["frame_index"] = rep["bottom_frame"]
            if f.get("timestamp_sec") is None:
                f["timestamp_sec"] = rep["bottom_sec"]

        clean_findings.append(f)

    # Check completeness: ensure every active rule appears at least once (prevents silent truncation)
    present_ids = {str(f.get("criterion_id", "")).strip() for f in clean_findings}
    reps_list = analysis.get("reps", [])
    for rid, rule in active_by_id.items():
        if rid not in present_ids:
            overrides.append(
                {
                    "criterion_id": rid,
                    "rep": "None",
                    "action": "backfilled_missing",
                    "reason": "Rule was missing from LLM output (e.g. truncated response); backfilled as cannot_assess.",
                }
            )
            clean_findings.append(
                {
                    "rep_number": reps_list[0]["rep_number"] if (reps_list and rule.get("side_view_status") != "not_assessable" and rid != "SETUP-RACK-01") else None,
                    "criterion_id": rid,
                    "criterion_name": rule.get("name", rid),
                    "source_ref": rule.get("source", ""),
                    "verdict": "cannot_assess",
                    "timestamp_sec": reps_list[0]["bottom_sec"] if reps_list else None,
                    "frame_index": reps_list[0]["bottom_frame"] if reps_list else None,
                    "measurement": "Not returned by LLM",
                    "explanation": rule.get("document_gaps", "LLM omitted this criterion; marked cannot_assess rather than silently dropping it."),
                    "actionable_feedback": rule.get("coaching_cues", ""),
                    "uncertainty": "Guardrail backfill: model response omitted this active rule.",
                }
            )

    report["findings"] = clean_findings
    report["guardrail_overrides"] = overrides
    return report, overrides


def _compact_heuristics() -> dict[str, str]:
    return {k: f"{v['value']} {v['unit']}" for k, v in APP_HEURISTICS.items()}


def _compact_rep(rep: dict[str, Any]) -> dict[str, Any]:
    m = rep["measurements"]
    v = rep["visibility"]
    compact_m = {
        "depth_px": m.get("hip_below_knee_px"),
        "depth_torso_pct": m.get("hip_below_knee_torso_pct"),
        "depth_flag": m.get("depth_preliminary"),
        "back_deg": m.get("back_angle_bottom_deg"),
        "back_delta_deg": m.get("back_angle_change_early_ascent_deg"),
        "hip_deg": m.get("hip_angle_bottom_deg"),
        "knee_deg": m.get("knee_angle_bottom_deg"),
        "hip_sh_ratio": m.get("hip_vs_shoulder_rise_ratio"),
        "bar_drift_px": m.get("bar_horizontal_drift_px"),
        "bar_drift_pct": m.get("bar_horizontal_drift_torso_pct"),
        "bar_midfoot_pct": m.get("bar_offset_from_midfoot_torso_pct"),
        "bar_bias": m.get("bar_direction_bias"),
        "dwell_ms": m.get("bottom_dwell_ms"),
        "knee_toe_pct": m.get("knee_past_toe_torso_pct"),
        "head_deg": m.get("head_tilt_proxy_deg"),
    }
    return {
        "rep": rep["rep_number"],
        "frame": rep["bottom_frame"],
        "t": rep["bottom_sec"],
        "vis": {
            "hip": v["hip"],
            "knee": v["knee"],
            "sh": f"{v['shoulder']}({v['shoulder_status']})",
            "foot": v["foot"],
            "ear": f"{v['ear']}({v['ear_status']})",
            "bar": v["bar_confidence"],
        },
        "m": {k: val for k, val in compact_m.items() if val is not None},
    }


def _static_rule_finding(rule: dict[str, Any], reason_override: str | None = None) -> dict[str, Any]:
    sv = rule.get("side_view_status", "not_assessable")
    return {
        "rep_number": None,
        "criterion_id": rule["id"],
        "criterion_name": rule.get("name", rule["id"]),
        "source_ref": rule.get("source", ""),
        "verdict": "cannot_assess",
        "timestamp_sec": None,
        "frame_index": None,
        "measurement": (
            "Not assessable (side view)"
            if sv == "not_assessable"
            else "Requires visual/context check"
        ),
        "explanation": reason_override or rule.get("document_gaps", "Cannot verify from 2D side-view tracking."),
        "actionable_feedback": rule.get("coaching_cues", ""),
        "uncertainty": (
            "Deterministic skill rule: side-view camera limitation."
            if sv == "not_assessable"
            else "Snapshot vision model unavailable on this account; 2D pose lines alone cannot verify this."
        ),
    }


def run_assessment_agent(
    skill: dict[str, Any],
    analysis: dict[str, Any],
    vision_check: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Call Groq with compact skill + measurements under TPM limits, with model fallback & guardrails."""
    models = discover_models()
    if not models["configured"]:
        fallback = _build_deterministic_fallback_report(
            skill, analysis, vision_check, "GROQ_API_KEY is not set in .env"
        )
        fallback, overrides = apply_guardrails(fallback, skill, analysis, vision_check)
        return fallback, {
            "mode": "deterministic_fallback",
            "model": None,
            "latency_ms": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "guardrail_overrides_count": len(overrides),
        }

    api_key = _get_api_key()
    client = OpenAI(api_key=api_key, base_url=GROQ_BASE_URL)
    vision_ran = bool(vision_check.get("ran"))

    # Route unobservable side-view / vision-only rules deterministically from the skill file
    # to keep prompts and completion tokens well inside Groq free-tier 8K TPM limits.
    llm_rules = []
    deterministic_findings: list[dict[str, Any]] = []
    for r in skill["active_rules"]:
        sv = r.get("side_view_status", "not_assessable")
        rid = r["id"]
        if sv == "not_assessable":
            deterministic_findings.append(_static_rule_finding(r))
        elif not vision_ran and rid in ("SPINE-01", "BARPLACE-01", "SETUP-RACK-01") and sv in ("partial", "requires_context"):
            deterministic_findings.append(_static_rule_finding(r))
        else:
            llm_rules.append(
                {
                    "id": rid,
                    "name": r.get("name"),
                    "src": r.get("source"),
                    "std": r.get("document_standard"),
                    "cue": r.get("coaching_cues"),
                }
            )

    reps = analysis.get("reps", [])
    compact_reps = [_compact_rep(rep) for rep in reps]
    multi_rep = len(reps) >= 3

    # Build rule lookup for hydrating canonical names/citations/cues from the skill file
    # (prevents wasting completion tokens repeating long citations 5x across reps!)
    rule_full_lookup = {r["id"]: r for r in skill["active_rules"]}

    system_prompt = (
        "You are RepCheck's embedded squat assessment agent. "
        "Apply ONLY the active rules in `rules`. Never present `heuristics_NOT_pdf` as PDF rules. "
        "Return `cannot_assess` when visibility is low/occluded, depth_flag is 'borderline'/'cannot_assess', or bar conf < 0.45. "
        "Emit ONE compact finding object per (rep, rule) in `reps` x `rules` (or r:null if 0 reps). "
        "To keep JSON compact across multi-rep sets, use SHORT keys per finding: "
        "r (rep int or null), id (criterion id from rules), "
        "v ('meets_standard'|'does_not_meet_standard'|'cannot_assess'), "
        "m (concise measurement + unit), e (<=15 words factual reason), "
        "f (<=15 words action grounded in rule cue), u (<=12 words caveat/uncertainty or ''). "
        "Top-level JSON keys: overall_summary (2 concise sentences), top_priority_cue (1 action), "
        "priority_rule_id (id from rules), style_context_note (if upright mismatch else ''), findings (array)."
    )

    user_payload = {
        "skill_hash": skill["skill_hash"],
        "usability": analysis["video_usability"],
        "issues": analysis["usability_issues"],
        "style_warning": analysis.get("style_warning") or "",
        "vision": vision_check.get("observations") if vision_ran else "unavailable",
        "heuristics_NOT_pdf": _compact_heuristics(),
        "rules": llm_rules,
        "reps": compact_reps,
    }
    payload_str = json.dumps(user_payload, ensure_ascii=False, separators=(",", ":"))
    est_prompt_tok = max(800, len(system_prompt + payload_str) // 4)
    # Keep prompt + max_tokens comfortably under Groq on_demand 8,000 TPM when possible
    safe_max_tokens = max(2400, min(5000 if not multi_rep else 4500, 7700 - est_prompt_tok))

    # Build fallback model chain from available Groq text models
    avail_set = set(models.get("available", []))
    candidate_models: list[str] = []
    primary = models["text_model"]
    if primary:
        candidate_models.append(primary)
    for m in ("openai/gpt-oss-20b", "qwen/qwen3.8-27b", "llama-3.3-70b-versatile"):
        if m in avail_set and m not in candidate_models:
            candidate_models.append(m)

    reps_by_num = {rep["rep_number"]: rep for rep in reps}
    last_err = ""
    t_total = time.perf_counter()
    for cand_model in candidate_models:
        t0 = time.perf_counter()
        try:
            extra_kwargs: dict[str, Any] = {}
            if any(tag in cand_model.lower() for tag in ("gpt-oss", "qwen3", "deepseek-r1")):
                extra_kwargs["reasoning_effort"] = "low"

            try:
                resp = client.chat.completions.create(
                    model=cand_model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": payload_str},
                    ],
                    response_format={"type": "json_object"},
                    temperature=0.1,
                    max_tokens=safe_max_tokens,
                    **extra_kwargs,
                )
            except Exception as inner_exc:
                msg_low = str(inner_exc).lower()
                if extra_kwargs and ("reasoning_effort" in msg_low or "unknown" in msg_low or "unsupported" in msg_low):
                    resp = client.chat.completions.create(
                        model=cand_model,
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": payload_str},
                        ],
                        response_format={"type": "json_object"},
                        temperature=0.1,
                        max_tokens=safe_max_tokens,
                    )
                else:
                    raise

            latency_ms = int((time.perf_counter() - t0) * 1000)
            choice = resp.choices[0]
            finish_reason = getattr(choice, "finish_reason", None)
            raw_content = choice.message.content or "{}"
            parsed = _extract_json(raw_content)

            # Hydrate compact findings straight from skills/low_bar_squat.md canonical metadata
            hydrated_findings: list[dict[str, Any]] = []
            for raw_f in parsed.get("findings") or []:
                cid = str(raw_f.get("id") or raw_f.get("criterion_id") or "").strip()
                rnum = raw_f.get("r") if "r" in raw_f else raw_f.get("rep_number")
                rule_obj = rule_full_lookup.get(cid)
                rep_obj = reps_by_num.get(rnum) if isinstance(rnum, int) else None
                hydrated_findings.append(
                    {
                        "rep_number": rnum,
                        "criterion_id": cid,
                        "criterion_name": (rule_obj or {}).get("name", raw_f.get("criterion_name", cid)),
                        "source_ref": (rule_obj or {}).get("source", raw_f.get("source_ref", "")),
                        "verdict": raw_f.get("v") or raw_f.get("verdict") or "cannot_assess",
                        "timestamp_sec": (
                            raw_f.get("timestamp_sec")
                            if raw_f.get("timestamp_sec") is not None
                            else (rep_obj["bottom_sec"] if rep_obj else None)
                        ),
                        "frame_index": (
                            raw_f.get("frame_index")
                            if raw_f.get("frame_index") is not None
                            else (rep_obj["bottom_frame"] if rep_obj else None)
                        ),
                        "measurement": raw_f.get("m") or raw_f.get("measurement") or "",
                        "explanation": raw_f.get("e") or raw_f.get("explanation") or "",
                        "actionable_feedback": (
                            raw_f.get("f")
                            or raw_f.get("actionable_feedback")
                            or (rule_obj or {}).get("coaching_cues", "")
                        ),
                        "uncertainty": raw_f.get("u") or raw_f.get("uncertainty") or "",
                    }
                )

            # Hydrate priority citation from skill file
            pr_id = str(parsed.get("priority_rule_id") or "").strip()
            if pr_id in rule_full_lookup:
                parsed["priority_source_ref"] = rule_full_lookup[pr_id].get("source", "")
            elif not parsed.get("priority_source_ref"):
                parsed["priority_source_ref"] = "Ref p. 1-35"

            # Append deterministic side-view / vision-gated findings straight from the skill file
            llm_ids = {f.get("criterion_id") for f in hydrated_findings}
            for sf in deterministic_findings:
                if sf["criterion_id"] not in llm_ids:
                    hydrated_findings.append(sf)
            parsed["findings"] = hydrated_findings

            if not parsed.get("side_view_limitations"):
                parsed["side_view_limitations"] = [
                    r.get("name", r["id"])
                    for r in skill["active_rules"]
                    if r.get("side_view_status") == "not_assessable"
                ]

            parsed, overrides = apply_guardrails(parsed, skill, analysis, vision_check)
            if finish_reason == "length":
                overrides.append(
                    {
                        "criterion_id": "RESPONSE",
                        "rep": "None",
                        "action": "truncated_warning",
                        "reason": "Model hit max_tokens ceiling; missing rules were backfilled as cannot_assess.",
                    }
                )
                parsed["guardrail_overrides"] = overrides

            prompt_tok = int(getattr(resp.usage, "prompt_tokens", 0) or 0)
            comp_tok = int(getattr(resp.usage, "completion_tokens", 0) or 0)
            return parsed, {
                "mode": "groq_llm",
                "model": cand_model,
                "latency_ms": latency_ms,
                "prompt_tokens": prompt_tok,
                "completion_tokens": comp_tok,
                "finish_reason": finish_reason,
                "guardrail_overrides_count": len(overrides),
                "fallback_from": primary if cand_model != primary else None,
            }
        except Exception as exc:
            last_err = str(exc)
            # Only retry another model on rate-limit / token-limit / transient errors
            continue

    fallback = _build_deterministic_fallback_report(
        skill, analysis, vision_check, f"Groq API error: {last_err}"
    )
    fallback, overrides = apply_guardrails(fallback, skill, analysis, vision_check)
    return fallback, {
        "mode": "deterministic_fallback",
        "model": primary,
        "latency_ms": int((time.perf_counter() - t_total) * 1000),
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "guardrail_overrides_count": len(overrides),
        "error": last_err,
    }


def diff_reports(prev_report: dict[str, Any], new_report: dict[str, Any]) -> list[dict[str, Any]]:
    """Compare two assessment reports so live rulebook edits show exact verdict flips."""
    def key(f: dict[str, Any]) -> str:
        return f"{f.get('rep_number') if f.get('rep_number') is not None else 'set'}::{f.get('criterion_id')}"

    prev_map = {key(f): f for f in prev_report.get("findings", [])}
    new_map = {key(f): f for f in new_report.get("findings", [])}
    all_keys = sorted(set(prev_map.keys()) | set(new_map.keys()))

    changes: list[dict[str, Any]] = []
    for k in all_keys:
        pf = prev_map.get(k)
        nf = new_map.get(k)
        pv = pf["verdict"] if pf else "removed_or_inactive"
        nv = nf["verdict"] if nf else "removed_or_inactive"
        ne = (nf.get("explanation") or "") if nf else ""
        if pv != nv or (pf and nf and pf.get("source_ref") != nf.get("source_ref")):
            changes.append(
                {
                    "rep_number": (nf or pf).get("rep_number"),
                    "criterion_id": (nf or pf).get("criterion_id"),
                    "criterion_name": (nf or pf).get("criterion_name"),
                    "before_verdict": pv,
                    "after_verdict": nv,
                    "before_source": pf.get("source_ref") if pf else None,
                    "after_source": nf.get("source_ref") if nf else None,
                    "after_explanation": ne,
                }
            )
    return changes
