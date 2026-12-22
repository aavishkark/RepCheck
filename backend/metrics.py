from __future__ import annotations

import math
from typing import Any

import numpy as np

from config import hval


def _dist(a: dict[str, float], b: dict[str, float]) -> float:
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


def _angle_between_deg(a: dict[str, float], b: dict[str, float], c: dict[str, float]) -> float:
    """Interior angle ABC in degrees."""
    v1 = np.array([a["x"] - b["x"], a["y"] - b["y"]], dtype=float)
    v2 = np.array([c["x"] - b["x"], c["y"] - b["y"]], dtype=float)
    n1, n2 = np.linalg.norm(v1), np.linalg.norm(v2)
    if n1 < 1e-6 or n2 < 1e-6:
        return float("nan")
    cos_t = float(np.clip(np.dot(v1, v2) / (n1 * n2), -1.0, 1.0))
    return float(np.degrees(np.arccos(cos_t)))


def _back_angle_from_horizontal(shoulder: dict[str, float], hip: dict[str, float]) -> float:
    """Angle of torso plane vs horizontal ground (0=flat, 90=vertical), matching Ref p. 9 Fig 2-5."""
    dx = abs(shoulder["x"] - hip["x"])
    dy = hip["y"] - shoulder["y"]  # positive when shoulder is above hip
    return float(np.degrees(np.arctan2(dy, max(dx, 1e-6))))


def _smooth_1d(arr: np.ndarray, window: int = 5) -> np.ndarray:
    if len(arr) < window or window < 3:
        return arr.copy()
    # Interpolate NaNs before smoothing, then keep track of original NaNs outside
    idx = np.arange(len(arr))
    valid = ~np.isnan(arr)
    if valid.sum() < 2:
        return arr.copy()
    filled = np.interp(idx, idx[valid], arr[valid])
    pad = window // 2
    padded = np.pad(filled, (pad, pad), mode="edge")
    kernel = np.ones(window, dtype=float) / window
    return np.convolve(padded, kernel, mode="valid")


def _status_from_vis(vis: float) -> str:
    if vis >= hval("landmark_observed_visibility"):
        return "observed"
    if vis >= hval("landmark_estimated_visibility"):
        return "estimated"
    return "occluded"


def select_dominant_side(frames: list[dict[str, Any]]) -> str:
    """Pick whichever body side (left or right) faces the camera more clearly."""
    key_joints = ["shoulder", "hip", "knee", "ankle", "heel", "foot_index"]
    scores = {"left": [], "right": []}
    for f in frames:
        lms = f.get("landmarks")
        if not lms:
            continue
        for side in ("left", "right"):
            for j in key_joints:
                pt = lms.get(f"{side}_{j}")
                if pt:
                    scores[side].append(pt["v"])
    left_avg = float(np.mean(scores["left"])) if scores["left"] else 0.0
    right_avg = float(np.mean(scores["right"])) if scores["right"] else 0.0
    return "left" if left_avg >= right_avg else "right"


def _interpolate_series(values: list[float | None]) -> tuple[np.ndarray, list[bool]]:
    n = len(values)
    arr = np.array([np.nan if v is None else float(v) for v in values], dtype=float)
    valid = ~np.isnan(arr)
    is_interp = (~valid).tolist()
    if valid.sum() >= 2:
        idx = np.arange(n)
        arr = np.interp(idx, idx[valid], arr[valid])
    return arr, is_interp


def detect_reps(
    hip_y_smooth: np.ndarray,
    timestamps: list[float],
    torso_len_px: float,
    valid_mask: np.ndarray,
) -> list[dict[str, Any]]:
    """
    Detect squat reps from smoothed vertical hip position (image y: larger = lower).
    Uses prominence/hysteresis based on torso length so walkout wiggle is ignored.
    """
    if len(hip_y_smooth) < 10 or torso_len_px < 10 or valid_mask.sum() < 10:
        return []

    y = hip_y_smooth.copy()
    valid_y = y[valid_mask]
    y_min = float(np.percentile(valid_y, 10))  # standing top
    y_max = float(np.percentile(valid_y, 95))  # bottom
    total_rom = y_max - y_min
    min_rom = max(torso_len_px * (hval("min_rep_rom_torso_pct") / 100.0), 18.0)
    if total_rom < min_rom:
        return []

    # State machine: standing -> descending -> ascending -> standing
    enter_thresh = y_min + total_rom * 0.28
    exit_thresh = y_min + total_rom * 0.25
    bottom_min_depth = y_min + max(min_rom * 0.85, total_rom * 0.55)

    reps: list[dict[str, Any]] = []
    state = "standing"
    start_idx = 0
    best_bottom_idx = 0
    best_bottom_y = -1.0

    for i in range(len(y)):
        if not valid_mask[i]:
            continue
        yi = float(y[i])
        if state == "standing":
            if yi > enter_thresh:
                # Backtrack to local minimum (standing peak) just before descent
                lookback = max(0, i - 25)
                seg = y[lookback : i + 1]
                start_idx = lookback + int(np.argmin(seg))
                state = "in_rep"
                best_bottom_idx = i
                best_bottom_y = yi
        elif state == "in_rep":
            if yi > best_bottom_y:
                best_bottom_y = yi
                best_bottom_idx = i
            # Exiting rep when back near top after reaching meaningful bottom
            if best_bottom_y >= bottom_min_depth and yi <= exit_thresh:
                end_idx = i
                dur = timestamps[end_idx] - timestamps[start_idx]
                rep_rom = best_bottom_y - min(float(y[start_idx]), float(y[end_idx]))
                if dur >= 0.7 and rep_rom >= min_rom:
                    reps.append(
                        {
                            "start_frame": int(start_idx),
                            "bottom_frame": int(best_bottom_idx),
                            "end_frame": int(end_idx),
                        }
                    )
                state = "standing"
                best_bottom_y = -1.0

    # Handle clip that ends slightly before full standing lockout (only if clearly ascending)
    if state == "in_rep" and best_bottom_y >= bottom_min_depth:
        end_idx = len(y) - 1
        while end_idx > best_bottom_idx and not valid_mask[end_idx]:
            end_idx -= 1
        rise = best_bottom_y - float(y[end_idx])
        dur = timestamps[end_idx] - timestamps[start_idx]
        if rise >= 0.55 * (best_bottom_y - float(y[start_idx])) and dur >= 0.7:
            reps.append(
                {
                    "start_frame": int(start_idx),
                    "bottom_frame": int(best_bottom_idx),
                    "end_frame": int(end_idx),
                }
            )

    return reps


def analyze_movement(
    frames: list[dict[str, Any]],
    width: int,
    height: int,
    fps: float,
    bar_track_meta: dict[str, Any],
) -> dict[str, Any]:
    """Compute camera quality, dominant side, rep segmentation, and per-rep metrics."""
    n = len(frames)
    if n == 0:
        return {
            "video_usability": "unsuitable",
            "usability_issues": ["No readable frames found in video."],
            "dominant_side": "right",
            "facing_direction": "unknown",
            "reps": [],
            "style_warning": None,
            "summary_stats": {},
        }

    side = select_dominant_side(frames)
    timestamps = [float(f["timestamp_sec"]) for f in frames]

    # Collect per-frame visibility & coords for dominant side + shoulder span check
    def pt_px(frame: dict[str, Any], name: str) -> dict[str, float] | None:
        lms = frame.get("landmarks")
        if not lms:
            return None
        p = lms.get(name)
        if not p:
            return None
        return {"x": p["x"] * width, "y": p["y"] * height, "nx": p["x"], "ny": p["y"], "v": p["v"]}

    pose_present_count = sum(1 for f in frames if f.get("landmarks"))
    pose_coverage = pose_present_count / max(n, 1)

    torso_lengths: list[float] = []
    shoulder_ratios: list[float] = []
    facing_votes: list[float] = []
    out_of_frame_counts = {"shoulder": 0, "hip": 0, "knee": 0, "ankle": 0, "foot": 0}
    vis_lists: dict[str, list[float]] = {
        k: [] for k in ["shoulder", "hip", "knee", "ankle", "heel", "foot_index", "ear"]
    }

    hip_y_raw: list[float | None] = []
    bar_y_raw: list[float | None] = []
    bar_vis_list: list[float] = []

    for f in frames:
        sh = pt_px(f, f"{side}_shoulder")
        hp = pt_px(f, f"{side}_hip")
        kn = pt_px(f, f"{side}_knee")
        ak = pt_px(f, f"{side}_ankle")
        hl = pt_px(f, f"{side}_heel")
        ft = pt_px(f, f"{side}_foot_index")
        er = pt_px(f, f"{side}_ear")
        lsh = pt_px(f, "left_shoulder")
        rsh = pt_px(f, "right_shoulder")

        for k, p in [
            ("shoulder", sh),
            ("hip", hp),
            ("knee", kn),
            ("ankle", ak),
            ("heel", hl),
            ("foot_index", ft),
            ("ear", er),
        ]:
            if p:
                vis_lists[k].append(p["v"])
                if k in out_of_frame_counts and (
                    p["nx"] < 0.01 or p["nx"] > 0.99 or p["ny"] < 0.01 or p["ny"] > 0.99
                ):
                    out_of_frame_counts[k] += 1
            else:
                vis_lists[k].append(0.0)
        if ft and (ft["nx"] < 0.01 or ft["nx"] > 0.99 or ft["ny"] < 0.01 or ft["ny"] > 0.99):
            out_of_frame_counts["foot"] += 1

        if sh and hp and sh["v"] >= 0.4 and hp["v"] >= 0.4:
            tl = _dist(sh, hp)
            if tl > 10:
                torso_lengths.append(tl)
                if lsh and rsh and lsh["v"] >= 0.5 and rsh["v"] >= 0.5:
                    shoulder_ratios.append(abs(lsh["x"] - rsh["x"]) / tl)
        if hl and ft and hl["v"] >= 0.45 and ft["v"] >= 0.45:
            dx_foot = ft["x"] - hl["x"]
            if abs(dx_foot) > 4:
                facing_votes.append(dx_foot)

        if hp and hp["v"] >= hval("landmark_estimated_visibility"):
            hip_y_raw.append(hp["y"])
        else:
            hip_y_raw.append(None)

        bar = f.get("bar")
        if bar and bar.get("x") is not None and bar.get("confidence", 0.0) >= 0.25:
            bar_y_raw.append(bar["y"] * height)
            bar_vis_list.append(float(bar.get("confidence", 0.0)))
        else:
            bar_y_raw.append(None)
            bar_vis_list.append(0.0)

    median_torso_px = float(np.median(torso_lengths)) if torso_lengths else 0.0
    median_shoulder_ratio = float(np.median(shoulder_ratios)) if shoulder_ratios else 0.0
    avg_vis = {k: round(float(np.mean(v)) if v else 0.0, 3) for k, v in vis_lists.items()}
    bar_avg_conf = float(np.mean(bar_vis_list)) if bar_vis_list else 0.0

    # Determine facing direction (+1 right, -1 left)
    if facing_votes:
        facing_sign = 1.0 if float(np.median(facing_votes)) >= 0 else -1.0
        facing_dir = "right" if facing_sign > 0 else "left"
    else:
        facing_sign = 1.0
        facing_dir = "unknown"

    # Evaluate framing / camera usability honestly
    usability_issues: list[str] = []
    blocking_issues = 0
    if pose_coverage < 0.5:
        usability_issues.append(
            f"Body pose was only detected in {pose_coverage*100:.0f}% of frames."
        )
        blocking_issues += 1
    if median_torso_px < height * 0.08:
        usability_issues.append("Lifter appears very small or unclear in the frame.")
        blocking_issues += 1
    if median_shoulder_ratio > hval("side_view_shoulder_width_ratio_max"):
        usability_issues.append(
            f"Camera appears angled front/45° rather than true side view "
            f"(shoulder span = {median_shoulder_ratio:.2f}× torso length; heuristic max {hval('side_view_shoulder_width_ratio_max'):.2f}). "
            f"Depth and bar path measurements are unreliable from this angle."
        )
        blocking_issues += 1
    for part in ("hip", "knee", "ankle", "foot"):
        frac = out_of_frame_counts[part] / max(n, 1)
        if frac > 0.25:
            usability_issues.append(
                f"The {part} is cropped near or outside the frame edge in {frac*100:.0f}% of frames."
            )
            if part in ("hip", "knee"):
                blocking_issues += 1
    if avg_vis["hip"] < hval("landmark_estimated_visibility"):
        usability_issues.append(
            f"Hip landmark has low average visibility ({avg_vis['hip']:.2f})—likely occluded by weight plates or clothing."
        )
    if avg_vis["knee"] < hval("landmark_estimated_visibility"):
        usability_issues.append(
            f"Knee landmark has low average visibility ({avg_vis['knee']:.2f})."
        )
    plate_occ_sh = sum(
        1
        for f in frames
        if (f.get("landmarks") or {}).get(f"{side}_shoulder", {}).get("occluded_by_plate")
    )
    plate_occ_ear = sum(
        1
        for f in frames
        if (f.get("landmarks") or {}).get(f"{side}_ear", {}).get("occluded_by_plate")
    )
    if plate_occ_sh > n * 0.25 or plate_occ_ear > n * 0.25:
        usability_issues.append(
            f"Weight plate occludes the lifter's {'head/gaze ' if plate_occ_ear > n * 0.25 else ''}"
            f"{'and ' if (plate_occ_ear > n * 0.25 and plate_occ_sh > n * 0.25) else ''}"
            f"{'shoulder ' if plate_occ_sh > n * 0.25 else ''}"
            "in many frames—MediaPipe's raw visibility was capped so back angle is marked estimated and eye gaze is gated to cannot_assess."
        )
    if bar_avg_conf < hval("bar_confidence_min"):
        usability_issues.append(
            f"Barbell tracking confidence is low ({bar_avg_conf:.2f}). Try clicking the bar end on frame 1 or using a clearer side angle."
        )

    # Interpolate & smooth hip_y (or bar_y fallback if hips mostly hidden)
    hip_arr, hip_interp = _interpolate_series(hip_y_raw)
    hip_valid_mask = np.array([not m for m in hip_interp], dtype=bool)
    bar_arr, bar_interp = _interpolate_series(bar_y_raw)
    bar_valid_mask = np.array([not m for m in bar_interp], dtype=bool)

    rep_source = "hip"
    if hip_valid_mask.sum() >= 15:
        win = max(5, int(round(fps * 0.16)) | 1)
        hip_smooth = _smooth_1d(hip_arr, window=min(win, 11))
        raw_reps = detect_reps(hip_smooth, timestamps, median_torso_px, hip_valid_mask)
    else:
        raw_reps = []

    if not raw_reps and bar_valid_mask.sum() >= 15 and median_torso_px > 10:
        rep_source = "bar_fallback"
        win = max(5, int(round(fps * 0.16)) | 1)
        bar_smooth = _smooth_1d(bar_arr, window=min(win, 11))
        raw_reps = detect_reps(bar_smooth, timestamps, median_torso_px, bar_valid_mask)
        if raw_reps:
            usability_issues.append(
                "Reps were segmented from barbell vertical motion because hip tracking was sparse."
            )

    if not raw_reps:
        usability_issues.append(
            "No complete squat repetitions were detected (minimum ROM heuristic: "
            f"{hval('min_rep_rom_torso_pct'):.0f}% of torso height)."
        )

    if blocking_issues >= 2 or pose_coverage < 0.35 or not raw_reps:
        video_usability = "unsuitable" if (blocking_issues >= 2 or pose_coverage < 0.35) else "limited"
    elif usability_issues:
        video_usability = "limited"
    else:
        video_usability = "good"

    # Compute rich, honest per-rep metrics
    reps_out: list[dict[str, Any]] = []
    back_angles_all_bottom: list[float] = []

    for idx, rr in enumerate(raw_reps, start=1):
        sf, bf, ef = rr["start_frame"], rr["bottom_frame"], rr["end_frame"]
        rep_frames = frames[sf : ef + 1]
        bframe = frames[bf]
        sframe = frames[sf]

        sh_b = pt_px(bframe, f"{side}_shoulder")
        hp_b = pt_px(bframe, f"{side}_hip")
        kn_b = pt_px(bframe, f"{side}_knee")
        ak_b = pt_px(bframe, f"{side}_ankle")
        ft_b = pt_px(bframe, f"{side}_foot_index")
        er_b = pt_px(bframe, f"{side}_ear")

        # Window-averaged visibility around bottom (±2 frames) for robustness
        bwin = frames[max(sf, bf - 2) : min(ef + 1, bf + 3)]

        def win_vis(jname: str) -> float:
            vals = [pt_px(fr, f"{side}_{jname}")["v"] for fr in bwin if pt_px(fr, f"{side}_{jname}")]
            return round(float(np.mean(vals)) if vals else 0.0, 3)

        hip_v = win_vis("hip")
        knee_v = win_vis("knee")
        sh_v = win_vis("shoulder")
        ankle_v = win_vis("ankle")
        heel_v = win_vis("heel")
        toe_v = win_vis("foot_index")
        ear_v = win_vis("ear")
        foot_v = round(min(heel_v, toe_v), 3)

        # Estimate rep torso length (from standing or median)
        rep_torso_px = median_torso_px
        sh_s = pt_px(sframe, f"{side}_shoulder")
        hp_s = pt_px(sframe, f"{side}_hip")
        if sh_s and hp_s and sh_s["v"] >= 0.5 and hp_s["v"] >= 0.5:
            t_cand = _dist(sh_s, hp_s)
            if t_cand > 15:
                rep_torso_px = 0.5 * median_torso_px + 0.5 * t_cand

        # --- 1. Depth (hip vs knee at bottom) ---
        depth_status = "cannot_assess"
        hip_below_knee_px = None
        hip_below_knee_torso_pct = None
        if (
            hp_b
            and kn_b
            and hip_v >= hval("landmark_estimated_visibility")
            and knee_v >= hval("landmark_estimated_visibility")
            and rep_torso_px > 10
        ):
            # Positive => hip y > knee y => hip BELOW knee in image coordinates
            hip_below_knee_px = round(hp_b["y"] - kn_b["y"], 1)
            hip_below_knee_torso_pct = round((hip_below_knee_px / rep_torso_px) * 100.0, 1)
            band = hval("depth_borderline_band_torso_pct")
            if abs(hip_below_knee_torso_pct) <= band or _status_from_vis(min(hip_v, knee_v)) == "estimated":
                depth_status = "borderline"
            elif hip_below_knee_torso_pct > band:
                depth_status = "below_parallel"
            else:
                depth_status = "above_parallel"

        # --- 2. Diagnostic angles at bottom (Ref p. 9 Fig 2-5) ---
        back_angle_bottom = None
        hip_angle_bottom = None
        knee_angle_bottom = None
        if sh_b and hp_b and sh_v >= hval("landmark_estimated_visibility") and hip_v >= hval("landmark_estimated_visibility"):
            back_angle_bottom = round(_back_angle_from_horizontal(sh_b, hp_b), 1)
            back_angles_all_bottom.append(back_angle_bottom)
        if sh_b and hp_b and kn_b and min(sh_v, hip_v, knee_v) >= hval("landmark_estimated_visibility"):
            hip_angle_bottom = round(_angle_between_deg(sh_b, hp_b, kn_b), 1)
        if hp_b and kn_b and ak_b and min(hip_v, knee_v, ankle_v) >= hval("landmark_estimated_visibility"):
            knee_angle_bottom = round(_angle_between_deg(hp_b, kn_b, ak_b), 1)

        # --- 3. Early ascent hip drive & back angle delta ---
        ascent_len = ef - bf
        early_idx = bf + max(1, int(round(ascent_len * 0.35)))
        early_idx = min(early_idx, ef)
        eframe = frames[early_idx]
        sh_e = pt_px(eframe, f"{side}_shoulder")
        hp_e = pt_px(eframe, f"{side}_hip")

        back_angle_early_ascent = None
        back_angle_change_early_deg = None
        hip_rise_px = None
        shoulder_rise_px = None
        hip_vs_shoulder_rise_ratio = None
        if (
            back_angle_bottom is not None
            and sh_e
            and hp_e
            and sh_b
            and hp_b
            and min(sh_e["v"], hp_e["v"]) >= hval("landmark_estimated_visibility")
        ):
            back_angle_early_ascent = round(_back_angle_from_horizontal(sh_e, hp_e), 1)
            # Negative = torso became MORE horizontal (flopping forward / hips shooting up)
            # Positive = torso became MORE vertical (chest lifting first)
            back_angle_change_early_deg = round(back_angle_early_ascent - back_angle_bottom, 1)
            hip_rise_px = round(hp_b["y"] - hp_e["y"], 1)  # positive = moved UP
            shoulder_rise_px = round(sh_b["y"] - sh_e["y"], 1)
            if shoulder_rise_px > 5:
                hip_vs_shoulder_rise_ratio = round(hip_rise_px / shoulder_rise_px, 2)

        # --- 4. Bar path & midfoot alignment ---
        bar_pts = [
            fr["bar"]
            for fr in rep_frames
            if fr.get("bar")
            and fr["bar"].get("x") is not None
            and fr["bar"].get("confidence", 0.0) >= 0.35
        ]
        bar_rep_conf = round(
            float(np.mean([fr["bar"].get("confidence", 0.0) for fr in rep_frames if fr.get("bar")]))
            if rep_frames
            else 0.0,
            3,
        )
        bar_coverage = len(bar_pts) / max(len(rep_frames), 1)

        # Midfoot reference (median across rep while foot is planted)
        midfoot_xs: list[float] = []
        midfoot_ys: list[float] = []
        for fr in rep_frames:
            hl = pt_px(fr, f"{side}_heel")
            ft = pt_px(fr, f"{side}_foot_index")
            if hl and ft and min(hl["v"], ft["v"]) >= hval("landmark_estimated_visibility"):
                midfoot_xs.append(0.5 * (hl["x"] + ft["x"]))
                midfoot_ys.append(0.5 * (hl["y"] + ft["y"]))
        midfoot_x = float(np.median(midfoot_xs)) if midfoot_xs else None
        midfoot_y = float(np.median(midfoot_ys)) if midfoot_ys else None

        bar_drift_px = None
        bar_drift_torso_pct = None
        bar_offset_midfoot_px = None
        bar_offset_midfoot_torso_pct = None
        bar_direction_bias = None
        if len(bar_pts) >= 5 and bar_coverage >= 0.5 and rep_torso_px > 10:
            xs = np.array([p["x"] * width for p in bar_pts], dtype=float)
            bar_drift_px = round(float(np.max(xs) - np.min(xs)), 1)
            bar_drift_torso_pct = round((bar_drift_px / rep_torso_px) * 100.0, 1)
            if midfoot_x is not None:
                # Signed offset in facing direction (+ = forward toward toes, - = behind midfoot)
                signed_offsets = (xs - midfoot_x) * facing_sign
                mean_off = float(np.mean(signed_offsets))
                max_abs_idx = int(np.argmax(np.abs(signed_offsets)))
                bar_offset_midfoot_px = round(mean_off, 1)
                bar_offset_midfoot_torso_pct = round((abs(mean_off) / rep_torso_px) * 100.0, 1)
                if signed_offsets[max_abs_idx] > 8:
                    bar_direction_bias = "forward_of_midfoot"
                elif signed_offsets[max_abs_idx] < -8:
                    bar_direction_bias = "behind_midfoot"
                else:
                    bar_direction_bias = "centered_over_midfoot"

        # --- 5. Bottom dwell time (bounce vs pause, Ref p. 32) ---
        rep_hip_y = hip_smooth[sf : ef + 1] if rep_source == "hip" else bar_arr[sf : ef + 1]
        rep_top_y = float(np.min(rep_hip_y))
        rep_bot_y = float(np.max(rep_hip_y))
        rom_px = max(rep_bot_y - rep_top_y, 1.0)
        dwell_thresh = rep_bot_y - 0.08 * rom_px
        dwell_frames = int(np.sum(rep_hip_y >= dwell_thresh))
        bottom_dwell_ms = int(round((dwell_frames / max(fps, 1.0)) * 1000.0))

        # --- 6. Knee past toe at bottom (partial, Ref p. 22) ---
        knee_past_toe_px = None
        knee_past_toe_torso_pct = None
        if (
            kn_b
            and ft_b
            and knee_v >= hval("landmark_estimated_visibility")
            and toe_v >= hval("landmark_estimated_visibility")
            and rep_torso_px > 10
        ):
            kpt = (kn_b["x"] - ft_b["x"]) * facing_sign
            knee_past_toe_px = round(kpt, 1)
            knee_past_toe_torso_pct = round((kpt / rep_torso_px) * 100.0, 1)

        # --- 7. Head/neck tilt proxy for eye gaze (partial, Ref pp. 23-26) ---
        head_tilt_proxy_deg = None
        if (
            er_b
            and sh_b
            and ear_v >= hval("landmark_estimated_visibility")
            and sh_v >= hval("landmark_estimated_visibility")
        ):
            # Relative angle between ear->shoulder segment and torso line (negative = chin tucked, positive = looking up)
            nose_b = pt_px(bframe, "nose")
            if nose_b and nose_b["v"] >= hval("landmark_estimated_visibility"):
                # Pitch of ear->nose line vs horizontal (positive = tilted up, negative = looking down)
                dx_hn = max((nose_b["x"] - er_b["x"]) * facing_sign, 1e-6)
                dy_hn = er_b["y"] - nose_b["y"]  # positive when nose is higher than ear
                head_tilt_proxy_deg = round(float(np.degrees(np.arctan2(dy_hn, dx_hn))), 1)

        reps_out.append(
            {
                "rep_number": idx,
                "start_frame": sf,
                "bottom_frame": bf,
                "end_frame": ef,
                "start_sec": round(timestamps[sf], 2),
                "bottom_sec": round(timestamps[bf], 2),
                "end_sec": round(timestamps[ef], 2),
                "duration_ms": int(round((timestamps[ef] - timestamps[sf]) * 1000.0)),
                "segmentation_source": rep_source,
                "visibility": {
                    "hip": hip_v,
                    "hip_status": _status_from_vis(hip_v),
                    "knee": knee_v,
                    "knee_status": _status_from_vis(knee_v),
                    "shoulder": sh_v,
                    "shoulder_status": _status_from_vis(sh_v),
                    "ankle": ankle_v,
                    "ankle_status": _status_from_vis(ankle_v),
                    "foot": foot_v,
                    "foot_status": _status_from_vis(foot_v),
                    "ear": ear_v,
                    "ear_status": _status_from_vis(ear_v),
                    "bar_confidence": bar_rep_conf,
                    "bar_coverage": round(bar_coverage, 3),
                },
                "measurements": {
                    "torso_length_px": round(rep_torso_px, 1),
                    "hip_below_knee_px": hip_below_knee_px,
                    "hip_below_knee_torso_pct": hip_below_knee_torso_pct,
                    "depth_preliminary": depth_status,
                    "back_angle_bottom_deg": back_angle_bottom,
                    "back_angle_early_ascent_deg": back_angle_early_ascent,
                    "back_angle_change_early_ascent_deg": back_angle_change_early_deg,
                    "hip_angle_bottom_deg": hip_angle_bottom,
                    "knee_angle_bottom_deg": knee_angle_bottom,
                    "hip_rise_early_px": hip_rise_px,
                    "shoulder_rise_early_px": shoulder_rise_px,
                    "hip_vs_shoulder_rise_ratio": hip_vs_shoulder_rise_ratio,
                    "bar_horizontal_drift_px": bar_drift_px,
                    "bar_horizontal_drift_torso_pct": bar_drift_torso_pct,
                    "bar_offset_from_midfoot_px": bar_offset_midfoot_px,
                    "bar_offset_from_midfoot_torso_pct": bar_offset_midfoot_torso_pct,
                    "bar_direction_bias": bar_direction_bias,
                    "midfoot_ref_px": (
                        {"x": round(midfoot_x, 1), "y": round(midfoot_y, 1)}
                        if midfoot_x is not None and midfoot_y is not None
                        else None
                    ),
                    "bottom_dwell_ms": bottom_dwell_ms,
                    "knee_past_toe_px": knee_past_toe_px,
                    "knee_past_toe_torso_pct": knee_past_toe_torso_pct,
                    "head_tilt_proxy_deg": head_tilt_proxy_deg,
                    "rom_px": round(rom_px, 1),
                },
            }
        )

    # Style mismatch check (low-bar vs high-bar / front squat, Ref pp. 12-15)
    style_warning = None
    if back_angles_all_bottom:
        avg_ba = float(np.mean(back_angles_all_bottom))
        if avg_ba > hval("back_angle_vertical_warn_deg"):
            style_warning = (
                f"Average bottom back angle is {avg_ba:.1f}° from horizontal (relatively upright). "
                "The reference document specifically evaluates the low-bar back squat (~45° torso angle, Ref pp. 12-15, 22). "
                "If this clip shows a high-bar or front squat, upright torso feedback reflects a style difference rather than necessarily poor form for that variant."
            )

    return {
        "video_usability": video_usability,
        "usability_issues": usability_issues,
        "dominant_side": side,
        "facing_direction": facing_dir,
        "median_torso_px": round(median_torso_px, 1),
        "median_shoulder_width_ratio": round(median_shoulder_ratio, 3),
        "pose_coverage": round(pose_coverage, 3),
        "avg_visibility": avg_vis,
        "bar_tracking": {
            "method": bar_track_meta.get("method", "unknown"),
            "avg_confidence": round(bar_avg_conf, 3),
            "calibrated_by_user": bool(bar_track_meta.get("calibrated_by_user", False)),
            "note": bar_track_meta.get("note", ""),
        },
        "style_warning": style_warning,
        "reps": reps_out,
    }
