from __future__ import annotations

import base64
import shutil
import subprocess
import urllib.request
from pathlib import Path
from typing import Any, Callable

import cv2
import mediapipe as mp
import numpy as np

from config import MODELS_DIR

MODEL_NAME = "pose_landmarker_heavy.task"
MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
    "pose_landmarker_heavy/float16/latest/pose_landmarker_heavy.task"
)

LANDMARK_MAP = {
    0: "nose",
    7: "left_ear",
    8: "right_ear",
    11: "left_shoulder",
    12: "right_shoulder",
    13: "left_elbow",
    14: "right_elbow",
    15: "left_wrist",
    16: "right_wrist",
    23: "left_hip",
    24: "right_hip",
    25: "left_knee",
    26: "right_knee",
    27: "left_ankle",
    28: "right_ankle",
    29: "left_heel",
    30: "right_heel",
    31: "left_foot_index",
    32: "right_foot_index",
}


def ensure_pose_model() -> Path:
    model_path = MODELS_DIR / MODEL_NAME
    if model_path.exists() and model_path.stat().st_size > 1_000_000:
        return model_path
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    urllib.request.urlretrieve(MODEL_URL, model_path)
    return model_path


def find_ffmpeg() -> str | None:
    found = shutil.which("ffmpeg")
    if found:
        return found
    # Check common Windows install location
    for cand in Path("C:/ffmpeg").glob("*/bin/ffmpeg.exe"):
        return str(cand)
    return None


def probe_video_info(video_path: Path) -> dict[str, Any]:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError("Could not open video file. The file may be corrupted or in an unsupported codec.")
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
    if fps <= 0 or fps > 240:
        fps = 30.0
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    ok, _ = cap.read()
    cap.release()
    if not ok or width == 0 or height == 0:
        raise ValueError("Video contains no readable frames.")
    duration_sec = (frame_count / fps) if frame_count > 0 else 0.0
    return {
        "fps": fps,
        "frame_count": frame_count,
        "width": width,
        "height": height,
        "duration_sec": duration_sec,
    }


def prepare_browser_video(input_path: Path, output_path: Path) -> tuple[Path, bool]:
    """
    Ensure the video is browser-playable H.264 MP4 (with faststart).
    Returns (path_to_use, was_transcoded).
    """
    ffmpeg_bin = find_ffmpeg()
    if not ffmpeg_bin:
        return input_path, False

    # Probe codec using ffprobe if adjacent to ffmpeg
    ffprobe_bin = str(Path(ffmpeg_bin).with_name("ffprobe.exe" if ffmpeg_bin.endswith(".exe") else "ffprobe"))
    needs_transcode = input_path.suffix.lower() not in (".mp4",)
    if not needs_transcode and Path(ffprobe_bin).exists():
        try:
            r = subprocess.run(
                [
                    ffprobe_bin,
                    "-v",
                    "error",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=codec_name,pix_fmt",
                    "-of",
                    "default=noprint_wrappers=1",
                    str(input_path),
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )
            out = r.stdout.lower()
            if "codec_name=h264" not in out or "pix_fmt=yuv420p" not in out:
                needs_transcode = True
        except Exception:
            needs_transcode = True

    if not needs_transcode:
        if input_path != output_path:
            shutil.copy2(input_path, output_path)
        return output_path, False

    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(input_path),
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "23",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        str(output_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if res.returncode != 0 or not output_path.exists():
        # Fall back to original if transcode fails
        return input_path, False
    return output_path, True


def _create_csrt():
    if hasattr(cv2, "TrackerCSRT_create"):
        return cv2.TrackerCSRT_create()
    if hasattr(cv2, "legacy") and hasattr(cv2.legacy, "TrackerCSRT_create"):
        return cv2.legacy.TrackerCSRT_create()
    raise RuntimeError("OpenCV CSRT tracker is not available in this installation.")


def _extract_patch(frame: np.ndarray, cx: float, cy: float, half: int) -> np.ndarray | None:
    h, w = frame.shape[:2]
    x1, y1 = int(round(cx - half)), int(round(cy - half))
    x2, y2 = int(round(cx + half)), int(round(cy + half))
    if x1 < 0 or y1 < 0 or x2 > w or y2 > h or (x2 - x1) < 10 or (y2 - y1) < 10:
        return None
    return frame[y1:y2, x1:x2].copy()


def _template_similarity(frame: np.ndarray, cx: float, cy: float, template: np.ndarray) -> float:
    th, tw = template.shape[:2]
    h, w = frame.shape[:2]
    pad = max(8, tw // 3)
    x1 = max(0, int(round(cx - tw / 2 - pad)))
    y1 = max(0, int(round(cy - th / 2 - pad)))
    x2 = min(w, int(round(cx + tw / 2 + pad)))
    y2 = min(h, int(round(cy + th / 2 + pad)))
    roi = frame[y1:y2, x1:x2]
    if roi.shape[0] < th or roi.shape[1] < tw:
        return 0.0
    res = cv2.matchTemplate(roi, template, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, _ = cv2.minMaxLoc(res)
    return float(max(0.0, min(1.0, max_val)))


def _auto_detect_bar_circle(
    frame_bgr: np.ndarray,
    pose_landmarks: dict[str, dict[str, float]] | None,
) -> tuple[float, float, float] | None:
    """
    Attempt to locate the circular weight plate / bar end sleeve near the lifter's shoulders.
    Returns (cx, cy, radius) in pixel coordinates, or None if no confident plate circle is found.
    """
    h, w = frame_bgr.shape[:2]
    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (9, 9), 2)

    # Search region around upper torso / shoulders if pose is available
    min_r = max(14, int(min(w, h) * 0.045))
    max_r = max(min_r + 10, int(min(w, h) * 0.24))

    anchor_x, anchor_y = w * 0.5, h * 0.35
    if pose_landmarks:
        pts = [
            pose_landmarks.get("left_shoulder"),
            pose_landmarks.get("right_shoulder"),
        ]
        valid = [p for p in pts if p and p["v"] >= 0.4]
        if valid:
            anchor_x = float(np.mean([p["x"] * w for p in valid]))
            anchor_y = float(np.mean([p["y"] * h for p in valid]))

    circles = cv2.HoughCircles(
        gray,
        cv2.HOUGH_GRADIENT,
        dp=1.2,
        minDist=max(30, min_r * 2),
        param1=100,
        param2=42,
        minRadius=min_r,
        maxRadius=max_r,
    )
    if circles is None:
        return None

    best = None
    best_score = -1.0
    max_dist = max(w, h) * 0.30
    for c in circles[0]:
        cx, cy, r = float(c[0]), float(c[1]), float(c[2])
        dist = float(np.hypot(cx - anchor_x, cy - anchor_y))
        if dist > max_dist:
            continue
        # Require inside frame mostly
        if cx < r * 0.4 or cx > w - r * 0.4 or cy < r * 0.4 or cy > h - r * 0.4:
            continue
        # Score: closer to shoulder height + moderate large radius
        prox_score = 1.0 - (dist / max_dist)
        size_score = min(1.0, r / max(min(w, h) * 0.14, 1.0))
        score = 0.7 * prox_score + 0.3 * size_score
        if score > best_score:
            best_score = score
            best = (cx, cy, r)

    if best is None:
        return None

    # Stage 2: refine center onto the inner barbell sleeve / collar inside the plate
    # (outer plate Hough circles can drift slightly off-center due to dark backgrounds/rigs).
    px, py, pr = best
    # Compute dark-plate mask in local ROI to find true centroid & bright metallic sleeve
    x1 = max(0, int(px - pr * 1.15))
    y1 = max(0, int(py - pr * 1.15))
    x2 = min(w, int(px + pr * 1.15))
    y2 = min(h, int(py + pr * 1.15))
    roi_gray = cv2.cvtColor(frame_bgr[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY)
    rh, rw = roi_gray.shape[:2]
    if rh > 20 and rw > 20:
        # Look for bright circular sleeve/cap near the plate center (inner 55% radius)
        yy, xx = np.ogrid[:rh, :rw]
        local_cx = px - x1
        local_cy = py - y1
        inner_mask = (xx - local_cx) ** 2 + (yy - local_cy) ** 2 <= (pr * 0.55) ** 2
        inner_vals = roi_gray[inner_mask]
        if inner_vals.size > 50:
            # Prefer a small circular metallic sleeve ring/endcap (brighter than dark plate face)
            sleeve_min = max(6, int(pr * 0.10))
            sleeve_max = max(sleeve_min + 4, int(pr * 0.32))
            roi_blur = cv2.GaussianBlur(roi_gray, (5, 5), 1.2)
            small_circles = cv2.HoughCircles(
                roi_blur,
                cv2.HOUGH_GRADIENT,
                dp=1.2,
                minDist=max(12, sleeve_min),
                param1=90,
                param2=22,
                minRadius=sleeve_min,
                maxRadius=sleeve_max,
            )
            if small_circles is not None:
                best_sc = None
                best_sc_score = -1.0
                for sc in small_circles[0]:
                    scx, scy, sr = float(sc[0]), float(sc[1]), float(sc[2])
                    d = float(np.hypot(scx - local_cx, scy - local_cy))
                    if d > pr * 0.45:
                        continue
                    # Favor bright metallic rim/cap close to outer plate center
                    s_mask = (xx - scx) ** 2 + (yy - scy) ** 2 <= max(sr, 4) ** 2
                    mean_lum = float(np.mean(roi_gray[s_mask])) if np.any(s_mask) else 0.0
                    # Contrast relative to surrounding plate ring
                    ring_mask = (
                        ((xx - scx) ** 2 + (yy - scy) ** 2 <= (sr * 2.0) ** 2) & (~s_mask)
                    )
                    ring_lum = float(np.mean(roi_gray[ring_mask])) if np.any(ring_mask) else mean_lum
                    contrast = max(0.0, mean_lum - ring_lum)
                    sc_score = (1.0 - d / (pr * 0.5)) * 0.45 + min(1.0, contrast / 80.0) * 0.55
                    if sc_score > best_sc_score:
                        best_sc_score = sc_score
                        best_sc = (x1 + scx, y1 + scy, pr, sr)
                if best_sc is not None:
                    return (best_sc[0], best_sc[1], best_sc[2])

            # Fallback refinement: centroid of bright pixels inside dark plate center
            med_lum = float(np.median(inner_vals))
            if med_lum < 75:  # dark plate
                bright = inner_mask & (roi_gray > med_lum + 45)
                if int(np.sum(bright)) > 15:
                    by_idx, bx_idx = np.where(bright)
                    return (float(x1 + np.median(bx_idx)), float(y1 + np.median(by_idx)), pr)

    return best


def track_barbell(
    frames_bgr: list[np.ndarray],
    seed_frame_idx: int,
    seed_cx: float,
    seed_cy: float,
    box_half: int,
) -> list[dict[str, Any]]:
    """
    Track barbell / plate center forward and backward from seed_frame_idx using CSRT,
    returning normalized (0..1) coordinates + template-match confidence per frame.
    """
    n = len(frames_bgr)
    if n == 0:
        return []
    h, w = frames_bgr[0].shape[:2]
    seed_frame_idx = max(0, min(n - 1, seed_frame_idx))

    half = max(14, min(box_half, min(w, h) // 4))
    bx1 = max(0, int(round(seed_cx - half)))
    by1 = max(0, int(round(seed_cy - half)))
    bw = min(w - bx1, half * 2)
    bh = min(h - by1, half * 2)
    init_bbox = (bx1, by1, max(12, bw), max(12, bh))

    template_half = max(12, min(half, 36))
    template_gray = _extract_patch(
        cv2.cvtColor(frames_bgr[seed_frame_idx], cv2.COLOR_BGR2GRAY),
        seed_cx,
        seed_cy,
        template_half,
    )

    results: list[dict[str, Any]] = [
        {"x": None, "y": None, "confidence": 0.0, "status": "lost"} for _ in range(n)
    ]
    results[seed_frame_idx] = {
        "x": round(seed_cx / w, 5),
        "y": round(seed_cy / h, 5),
        "confidence": 1.0,
        "status": "observed",
    }

    def run_direction(indices: range) -> None:
        if not indices:
            return
        tracker = _create_csrt()
        tracker.init(frames_bgr[seed_frame_idx], init_bbox)
        prev_cx, prev_cy = seed_cx, seed_cy
        max_jump = max(w, h) * 0.12
        for i in indices:
            ok, box = tracker.update(frames_bgr[i])
            if not ok:
                results[i] = {"x": None, "y": None, "confidence": 0.0, "status": "lost"}
                continue
            x, y, rw, rh = box
            cx = float(x + rw / 2.0)
            cy = float(y + rh / 2.0)
            jump = float(np.hypot(cx - prev_cx, cy - prev_cy))
            if jump > max_jump or cx < 0 or cy < 0 or cx > w or cy > h:
                results[i] = {"x": None, "y": None, "confidence": 0.0, "status": "lost"}
                continue
            prev_cx, prev_cy = cx, cy
            conf = 0.72
            if template_gray is not None:
                gray = cv2.cvtColor(frames_bgr[i], cv2.COLOR_BGR2GRAY)
                sim = _template_similarity(gray, cx, cy, template_gray)
                conf = round(0.35 + 0.65 * sim, 3)
            if conf >= 0.62:
                status = "observed"
            elif conf >= 0.40:
                status = "estimated"
            else:
                status = "uncertain"
            results[i] = {
                "x": round(cx / w, 5),
                "y": round(cy / h, 5),
                "confidence": round(conf, 3),
                "status": status,
            }

    # Forward
    if seed_frame_idx + 1 < n:
        run_direction(range(seed_frame_idx + 1, n))
    # Backward
    if seed_frame_idx - 1 >= 0:
        run_direction(range(seed_frame_idx - 1, -1, -1))

    return results


def _load_sampled_frames(
    video_path: Path, max_dim: int = 960, target_fps_cap: float = 30.0
) -> tuple[list[np.ndarray], list[float], list[int], dict[str, Any]]:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError("Cannot open video for tracking.")
    src_fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    if src_fps <= 0 or src_fps > 240:
        src_fps = 30.0
    src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    step = max(1, int(round(src_fps / target_fps_cap))) if src_fps > target_fps_cap + 2 else 1

    scale = 1.0
    if max(src_w, src_h) > max_dim:
        scale = max_dim / float(max(src_w, src_h))
    out_w = max(2, int(round(src_w * scale)))
    out_h = max(2, int(round(src_h * scale)))

    frames_bgr: list[np.ndarray] = []
    timestamps: list[float] = []
    orig_indices: list[int] = []

    raw_idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if raw_idx % step == 0:
            if scale < 0.999:
                frame = cv2.resize(frame, (out_w, out_h), interpolation=cv2.INTER_AREA)
            frames_bgr.append(frame)
            timestamps.append(round(raw_idx / src_fps, 4))
            orig_indices.append(raw_idx)
        raw_idx += 1
    cap.release()

    eff_fps = src_fps / step
    info = {
        "src_fps": round(src_fps, 3),
        "eff_fps": round(eff_fps, 3),
        "step": step,
        "src_width": src_w,
        "src_height": src_h,
        "width": out_w,
        "height": out_h,
        "src_frame_count": raw_idx,
        "duration_sec": round(raw_idx / src_fps, 3),
    }
    return frames_bgr, timestamps, orig_indices, info


def process_video_tracking(
    video_path: Path,
    bar_seed: dict[str, Any] | None = None,
    progress_cb: Callable[[str, str], None] | None = None,
) -> dict[str, Any]:
    """Run MediaPipe Pose Landmarker (VIDEO mode) + OpenCV CSRT barbell tracking."""
    if progress_cb:
        progress_cb("pose_model", "Loading MediaPipe pose model...")
    model_path = ensure_pose_model()

    if progress_cb:
        progress_cb("decoding", "Reading video frames...")
    frames_bgr, timestamps, orig_indices, info = _load_sampled_frames(video_path)
    if not frames_bgr:
        raise ValueError("No frames could be decoded from video.")

    if progress_cb:
        progress_cb("tracking_pose", f"Tracking body landmarks across {len(frames_bgr)} frames...")

    BaseOptions = mp.tasks.BaseOptions
    PoseLandmarker = mp.tasks.vision.PoseLandmarker
    PoseLandmarkerOptions = mp.tasks.vision.PoseLandmarkerOptions
    VisionRunningMode = mp.tasks.vision.RunningMode

    options = PoseLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(model_path)),
        running_mode=VisionRunningMode.VIDEO,
        num_poses=1,
        min_pose_detection_confidence=0.45,
        min_pose_presence_confidence=0.45,
        min_tracking_confidence=0.45,
    )

    pose_per_frame: list[dict[str, dict[str, float]] | None] = []
    with PoseLandmarker.create_from_options(options) as landmarker:
        last_ts_ms = -1
        for idx, bgr in enumerate(frames_bgr):
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            ts_ms = int(round(timestamps[idx] * 1000.0))
            if ts_ms <= last_ts_ms:
                ts_ms = last_ts_ms + 1
            last_ts_ms = ts_ms
            res = landmarker.detect_for_video(mp_img, ts_ms)
            if res.pose_landmarks and len(res.pose_landmarks) > 0:
                raw_lms = res.pose_landmarks[0]
                mapped: dict[str, dict[str, float]] = {}
                for lm_idx, name in LANDMARK_MAP.items():
                    lm = raw_lms[lm_idx]
                    vis = float(getattr(lm, "visibility", 1.0) or 0.0)
                    pres = float(getattr(lm, "presence", 1.0) or 0.0)
                    # Combined confidence
                    conf = round(min(vis, pres) if pres > 0 else vis, 3)
                    mapped[name] = {
                        "x": round(float(lm.x), 5),
                        "y": round(float(lm.y), 5),
                        "v": conf,
                    }
                pose_per_frame.append(mapped)
            else:
                pose_per_frame.append(None)

    # Barbell tracking
    if progress_cb:
        progress_cb("tracking_bar", "Tracking barbell path...")
    h, w = info["height"], info["width"]
    bar_track_meta: dict[str, Any] = {
        "method": "none",
        "calibrated_by_user": False,
        "seed_frame": None,
        "seed_norm": None,
        "note": "",
    }
    bar_per_frame: list[dict[str, Any]]

    if bar_seed is not None and "x" in bar_seed and "y" in bar_seed:
        sf = int(bar_seed.get("frame_index", 0))
        sf = max(0, min(len(frames_bgr) - 1, sf))
        sx = float(bar_seed["x"]) * w
        sy = float(bar_seed["y"]) * h
        box_half = int(min(w, h) * float(bar_seed.get("radius_frac", 0.07)))
        bar_per_frame = track_barbell(frames_bgr, sf, sx, sy, box_half=box_half)
        bar_track_meta = {
            "method": "csrt_user_calibrated",
            "calibrated_by_user": True,
            "seed_frame": sf,
            "seed_norm": {"x": round(float(bar_seed["x"]), 4), "y": round(float(bar_seed["y"]), 4)},
            "note": f"Tracked using OpenCV CSRT from user-selected bar end on frame {sf}.",
        }
    else:
        # Try auto-detecting a circular plate on one of the first few frames with pose
        detected = None
        detect_frame_idx = 0
        sample_candidates = [0, min(5, len(frames_bgr) - 1), min(15, len(frames_bgr) - 1)]
        for cand_idx in dict.fromkeys(sample_candidates):
            det = _auto_detect_bar_circle(frames_bgr[cand_idx], pose_per_frame[cand_idx])
            if det is not None:
                detected = det
                detect_frame_idx = cand_idx
                break
        if detected is not None:
            cx, cy, r = detected
            # Track tightly on the bar sleeve/inner plate region (reduces background drift)
            box_half = int(max(18, min(r * 0.45, min(w, h) * 0.085)))
            bar_per_frame = track_barbell(frames_bgr, detect_frame_idx, cx, cy, box_half=box_half)

            # Motion-consistency sanity check: reject static background clutter (wall/rack)
            # If the lifter's shoulders/hips clearly move vertically while the "bar" barely moves,
            # HoughCircles latched onto a non-barbell feature (e.g. an angled clip with elliptical plates).
            sh_ys = [
                (lm["left_shoulder"]["y"] + lm["right_shoulder"]["y"]) * 0.5
                for lm in pose_per_frame
                if lm and lm.get("left_shoulder") and lm.get("right_shoulder")
            ]
            bar_ys = [
                bp["y"] for bp in bar_per_frame if bp["y"] is not None and bp["confidence"] >= 0.35
            ]
            sh_rom = (max(sh_ys) - min(sh_ys)) if len(sh_ys) >= 10 else 0.0
            bar_rom = (max(bar_ys) - min(bar_ys)) if len(bar_ys) >= 10 else 0.0

            if sh_rom > 0.08 and bar_rom < sh_rom * 0.35:
                bar_per_frame = [
                    {"x": None, "y": None, "confidence": 0.0, "status": "rejected_static"}
                    for _ in frames_bgr
                ]
                bar_track_meta = {
                    "method": "rejected_static_background",
                    "calibrated_by_user": False,
                    "seed_frame": None,
                    "seed_norm": None,
                    "plate_radius_norm": None,
                    "note": (
                        f"Auto-detected circle barely moved ({bar_rom*100:.1f}% vs shoulder travel {sh_rom*100:.1f}% of frame height), "
                        "indicating background/wall clutter rather than the barbell (common on angled shots where plates appear elliptical). "
                        "Click the barbell end on the video to calibrate tracking."
                    ),
                }
            else:
                bar_track_meta = {
                    "method": "hough_plate_plus_sleeve_csrt",
                    "calibrated_by_user": False,
                    "seed_frame": detect_frame_idx,
                    "seed_norm": {"x": round(cx / w, 4), "y": round(cy / h, 4)},
                    "plate_radius_norm": round(r / max(min(w, h), 1), 4),
                    "note": (
                        f"Auto-detected circular weight plate on frame {detect_frame_idx} (r={r:.0f}px), "
                        "refined onto the inner barbell sleeve, verified vertical motion consistency, and tracked with OpenCV CSRT + template-match confidence. "
                        "Click the bar end on the video to recalibrate if needed."
                    ),
                }
        else:
            bar_per_frame = [
                {"x": None, "y": None, "confidence": 0.0, "status": "not_detected"}
                for _ in frames_bgr
            ]
            bar_track_meta = {
                "method": "not_detected",
                "calibrated_by_user": False,
                "seed_frame": None,
                "seed_norm": None,
                "note": (
                    "Auto-detect could not reliably lock onto a circular plate/bar end. "
                    "We never fake the barbell using the wrist or shoulder—click the bar end on the video to calibrate tracking."
                ),
            }

    # Annotate landmarks that lie behind the detected circular weight plate!
    # MediaPipe frequently outputs high synthetic visibility (~0.99) for occluded heads/shoulders.
    plate_r_px = float(bar_track_meta.get("plate_radius_norm") or 0.0) * min(w, h)
    frames_out: list[dict[str, Any]] = []
    for idx in range(len(frames_bgr)):
        lms = pose_per_frame[idx]
        bp = bar_per_frame[idx]
        if lms and bp and bp.get("x") is not None and bp.get("y") is not None and plate_r_px > 12:
            bcx, bcy = bp["x"] * w, bp["y"] * h
            for jname in ("nose", "left_ear", "right_ear", "left_shoulder", "right_shoulder", "left_elbow", "right_elbow"):
                pt = lms.get(jname)
                if not pt:
                    continue
                d_plate = float(np.hypot(pt["x"] * w - bcx, pt["y"] * h - bcy))
                if d_plate <= plate_r_px * 0.95:
                    # Mark as plate-occluded so downstream metrics/guardrails don't trust synthetic 0.99 vis!
                    pt["raw_v"] = pt["v"]
                    pt["occluded_by_plate"] = True
                    # Cap visibility into estimated/occluded band (ear/nose hidden behind plate => occluded)
                    if jname in ("nose", "left_ear", "right_ear"):
                        pt["v"] = round(min(pt["v"], 0.20), 3)
                    else:
                        pt["v"] = round(min(pt["v"], 0.45), 3)
        frames_out.append(
            {
                "frame_index": idx,
                "orig_frame_index": orig_indices[idx],
                "timestamp_sec": timestamps[idx],
                "landmarks": lms,
                "bar": bp,
            }
        )

    return {
        "video_info": info,
        "frames": frames_out,
        "bar_track_meta": bar_track_meta,
    }


def extract_frame_jpeg(video_path: Path, orig_frame_index: int, max_width: int = 720) -> bytes:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError("Cannot open video for frame extraction.")
    cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, orig_frame_index))
    ok, frame = cap.read()
    cap.release()
    if not ok or frame is None:
        raise ValueError(f"Could not read frame {orig_frame_index}.")
    h, w = frame.shape[:2]
    if w > max_width:
        scale = max_width / float(w)
        frame = cv2.resize(frame, (max_width, int(round(h * scale))), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 84])
    if not ok:
        raise ValueError("Failed to encode frame JPEG.")
    return buf.tobytes()


def frame_jpeg_base64(video_path: Path, orig_frame_index: int, max_width: int = 640) -> str:
    raw = extract_frame_jpeg(video_path, orig_frame_index, max_width=max_width)
    return base64.b64encode(raw).decode("ascii")
