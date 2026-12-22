---
skill_id: low_bar_back_squat_v1
title: Low-Bar Back Squat Assessment Skill
source_document: Document_for_skill.pdf (Reference pages 1-35; combined PDF pages 4-38)
citation_convention: Cite reference page numbers (Ref p. 1-35), NOT combined PDF page numbers.
squat_style_assumed: Low-bar back squat ("the squat" in the reference document)
last_updated: 2026-12-22
---

# Low-Bar Back Squat — Document-Derived Agent Skill

This file is the **single source of truth** used by RepCheck's embedded AI agent.
Edit any rule below (for example, flip `active: false`, adjust `document_standard`, or update `coaching_cues`) and click **Re-assess** in the app—no code change or video re-tracking is required.

## Core Principles for the Agent

1. **Document-only authority:** Base every verdict and coaching cue **strictly** on the rules below and their cited reference pages (`Ref p. 1-35`). Do **not** add generic gym advice or claim unstated numeric tolerances as document rules.
2. **Honesty over false precision:** If the video does not clearly show the required body points or context (occlusion by plates, cut-off frame, shaky tracking, missing rack, wrong view), return `cannot_assess` and explain why.
3. **Separate PDF rules from app heuristics:** When the vision pipeline applies an engineering heuristic (for example, deciding how much horizontal drift counts as "not vertical" or how close hip-vs-knee counts as "borderline"), explicitly label it as an **app tracking heuristic**, never as a threshold from the PDF.
4. **Style mismatch awareness:** This reference document explicitly teaches the **low-bar back squat** (`Ref pp. 2, 12-15, Fig 2-8`). It contrasts low-bar against high-bar and front squats, which require a more vertical back angle. If the video appears to show a high-bar or front squat, still assess against this document's criteria while clearly disclosing the style mismatch.
5. **Interrelated faults:** All squat criteria interact (`Ref p. 35`). Surface the most foundational, actionable priority cue rather than overwhelming the lifter.

---

## Criteria

### DEPTH-01
- name: Full Squat Depth
- active: true
- category: Primary
- side_view_status: assessable
- source: Ref p. 2 (Figure 2-1); Ref p. 15 (Squat Depth - Safety and Importance); Ref p. 17 (Figure 2-10); Ref p. 33; Ref p. 35 (Depth)
- required_evidence: hip_below_knee_px, bottom_frame_index, hip_visibility, knee_visibility
- document_standard: The hip joint—identified as the apex in the crease of the shorts (B in Figure 2-1)—must drop below parallel with the ground relative to the top of the patella (A in Figure 2-1). Any squat that does not reach this depth is a partial squat; having the undersurface of the thigh parallel to the ground is explicitly labeled a half-squat, not parallel (Figure 2-10). Never accept less than full depth.
- document_gaps: The document defines the visual plane (hip crease below top of patella) with no numeric millimeter/degree tolerance. Automated pose tracking estimates the anatomical hip joint center and knee joint center rather than the literal shorts crease and top of patella, so borderline results near parallel must be treated cautiously as `cannot_assess`.
- coaching_cues: Commit to reaching full depth below parallel. Common causes of squatting high listed in the document include not looking down, failing to shove the knees out parallel to the feet, a stance that is too narrow or too wide, or not committing to the bottom. Practice the unweighted bottom stretch position (elbows pushing knees out) and verify depth on every rep. If the weight is too heavy to squat below parallel, reduce the load ("If it's too heavy to squat below parallel, it's too heavy to have on your back," Ref p. 19).

### BARPATH-01
- name: Vertical Bar Path Over Midfoot
- active: true
- category: Primary
- side_view_status: assessable
- source: Ref pp. 6-12 (Loaded Human Movement, Figures 2-3 to 2-7); Ref p. 32 (Figure 2-22)
- required_evidence: bar_tracking_confidence, bar_horizontal_drift_torso_pct, bar_offset_from_midfoot_torso_pct, midfoot_visibility
- document_standard: Gravity acts straight down vertically. The most efficient bar path is a straight vertical line directly over the midfoot—halfway between the heel and toe ends of the shoe sole—through the full range of motion. Horizontal movement forward or back is not work against gravity and creates inefficient leverage. At very light loads where bodyweight dominates the system center of mass, the bar may sit slightly forward of midfoot; as weight increases toward 1RM, tolerable deviation approaches zero.
- document_gaps: The document states the ideal (straight vertical over midfoot) and notes deviation tolerance shrinks with load, but does not define a numeric horizontal drift threshold (in cm, pixels, or body-height percent) for sub-maximal sets. Load weight on the bar is also not reliably readable from side-view video alone.
- coaching_cues: Keep weight balanced evenly over the middle of the whole foot from start to finish. If the bar drifts forward, avoid letting the torso flop forward or keeping the back angle too vertical; sit back, lean forward appropriately, keep the chest up (lumbar/thoracic extension), shove knees out, and drive the hips straight up—not forward—out of the bottom.

### BACKANGLE-01
- name: Controlled Inclined Back Angle (~45 Degrees at Bottom)
- active: true
- category: Primary
- side_view_status: assessable
- source: Ref p. 9 (Figure 2-5); Ref p. 11; Ref p. 13 (Figure 2-8); Ref p. 22 (Figure 2-13); Ref p. 32 (Figure 2-22); Ref p. 33; Ref p. 35 (Back angle)
- required_evidence: back_angle_bottom_deg, back_angle_change_early_ascent_deg, shoulder_visibility, hip_visibility
- document_standard: The back angle (plane of the rigid torso relative to the horizontal floor) must NOT be vertical in the low-bar squat—it should be inclined at "about 45 degrees" at the bottom so the bar remains over the midfoot and the hamstrings remain loaded. It should also NOT become excessively horizontal ("flopping forward") during the drive up, which allows the bar to drop forward of the midfoot.
- document_gaps: The document gives "about 45 degrees" as an approximate teaching landmark, not a strict numeric pass/fail range. Natural segment-length proportions (femur vs torso length) and bar load affect the exact angle needed to keep the bar over midfoot.
- coaching_cues: Remember the torso is not supposed to stay vertical. Sit back, lean forward so the bar stays balanced over midfoot, keep the chest lifted and back tight to prevent flopping forward, and check whether bar placement is too high (which forces a more vertical torso).

### HIPDRIVE-01
- name: Hip Drive Out of the Bottom
- active: true
- category: Primary
- side_view_status: assessable
- source: Ref p. 1; Ref pp. 22-23 (Figure 2-14); Ref p. 32 (Figure 2-22); Ref p. 35 (Hip drive)
- required_evidence: hip_vs_shoulder_rise_ratio, back_angle_change_early_ascent_deg, hip_visibility, shoulder_visibility
- document_standard: Hip extension is the first part of the upward drive out of the bottom. Drive the sacral area / butt straight up in the air ("up, not forward"), imagining a chain hooked to the hips pulling straight up (Figure 2-14). Lifting the chest up first makes the back angle too vertical and kills posterior-chain power out of the bottom.
- document_gaps: Exact hip-vs-shoulder vertical velocity ratios are not specified in the document. Side-view hip/shoulder tracking can estimate whether the chest shoots up immediately or the hips shoot up while the torso collapses excessively forward (flopping forward, Figure 2-22).
- coaching_cues: Think about driving your hips straight up out of the bottom rather than lifting your chest or "pushing the floor like a leg press." Keep your eyes down on your floor focal point and maintain a tight back angle as the hips rise.

### REBOUND-01
- name: Stretch-Reflex Turnaround (No Pause at Bottom)
- active: true
- category: Secondary
- side_view_status: assessable
- source: Ref pp. 2-3; Ref p. 16; Ref p. 32
- required_evidence: bottom_dwell_ms, rep_duration_ms
- document_standard: Loaded squat reps should go down and immediately come back up ("don't stop at the bottom," Ref p. 32) so the eccentric stretch stores elastic energy and triggers the stretch reflex rebound out of the bottom.
- document_gaps: The document says "don't stop at the bottom" and describes a "slight rebound" without specifying an exact millisecond pause threshold. Note that intentional paused squats or the unweighted bottom-stretch drill (Ref pp. 21-22) deliberately hold the bottom position.
- coaching_cues: Descend smoothly and rebound straight out of the bottom by driving your hips up immediately—do not pause and lose tension in the hamstrings, glutes, and adductors.

### KNEEPOS-01
- name: Knees Slightly Forward of Toes at Bottom
- active: true
- category: Secondary
- side_view_status: partial
- source: Ref p. 14; Ref p. 17; Ref p. 22 (Figure 2-13)
- required_evidence: knee_past_toe_torso_pct, knee_visibility, foot_visibility
- document_standard: At the bottom of the low-bar squat, the knees should be "just a little in front of your toes" (Ref p. 22)—not shoved far forward over the midfoot like a partial squat, high-bar squat, or front squat, which shifts load onto the quadriceps and creates anterior knee shear (Ref p. 17).
- document_gaps: The document does not give a numeric cutoff for "just a little in front of your toes." Also depends on foot angle (~30° toe-out), which cannot be measured accurately from a 2D side view.
- coaching_cues: Sit the hips back and shove the knees out parallel to the feet so the knees stay just slightly ahead of the toes rather than shooting far forward.

### GAZE-01
- name: Eye Gaze Down / Neutral Chin-Down Neck Position
- active: true
- category: Secondary
- side_view_status: partial
- source: Ref pp. 22-26 (Figures 2-15, 2-16); Ref p. 32; Ref p. 35 (Eye gaze)
- required_evidence: head_tilt_proxy_deg, ear_visibility, shoulder_visibility
- document_standard: Keep the chin slightly down and eyes fixed on a spot on the floor 4-5 feet in front of you (or low on a close wall producing the same neck angle). Do NOT look up at the ceiling—upward gaze hyperextends the cervical spine, pulls the chest/knees/hips forward, slacks the hamstrings, and kills hip drive.
- document_gaps: Exact eye pupil direction is not observable from a side-view video; only head/neck orientation (ear-to-shoulder line relative to torso/horizontal) is observable as a proxy when the head is unoccluded.
- coaching_cues: Fix your eyes on one point on the floor 4-5 feet ahead (imagine holding a tennis ball gently under your chin, Figure 2-16) and hold that gaze throughout the entire descent and ascent.

### SPINE-01
- name: Flat, Rigid Lumbar and Thoracic Spine
- active: true
- category: Secondary
- side_view_status: partial
- source: Ref p. 4; Ref p. 11; Ref p. 22; Ref p. 29; Ref p. 32 (Figure 2-22)
- required_evidence: visual_spine_check, torso_visibility
- document_standard: Hold the back "as flat as you can get it" (Ref p. 22) in tight lumbar and thoracic extension, acting as a rigid transmission between the hips/legs and the bar (Ref pp. 4, 11, 29, 32).
- document_gaps: Standard 2D pose models only connect shoulder to hip with a straight line and cannot detect spinal flexion/rounding. Loose shirts, weight plates, and arm positions routinely hide true lumbar/thoracic curvature from side view. Return `cannot_assess` unless a clear visual image confirms it unambiguously.
- coaching_cues: Lift your elbows and chest together under the bar to set thoracic extension, take a big breath and hold it, and keep the entire trunk rigid through the rep.

### BARPLACE-01
- name: Low-Bar Placement (Below Spine of Scapula)
- active: true
- category: Secondary
- side_view_status: partial
- source: Ref p. 13; Ref p. 14; Ref pp. 29-31 (Figures 2-19, 2-20); Ref p. 35 (Bar placement)
- required_evidence: visual_bar_placement_check, shoulder_visibility
- document_standard: Place the barbell in the lowest secure position on the back—immediately below the spine of the scapula, resting on the shelf below the traps and on top of the posterior deltoids. Carrying the bar high on the traps forces a more vertical back angle and closed knee angle, reducing hamstring recruitment.
- document_gaps: In a strict side view, the weight plate almost always obscures the exact contact point of the bar on the scapular spine. Mark `cannot_assess` unless the shoulder/bar shelf is directly visible.
- coaching_cues: Feel for the ridge at the top of your shoulder blades (spine of the scapula) and set the bar immediately underneath it, lifting elbows and chest together to trap the bar securely.

### SETUP-RACK-01
- name: Rack Height, Walkout and Re-Rack Safety
- active: true
- category: Safety & Setup
- side_view_status: requires_context
- source: Ref pp. 26-27; Ref pp. 30-33 (Figure 2-21); Ref p. 35 (Rack height)
- required_evidence: rack_visible_in_video, unrack_visible, rerack_visible
- document_standard: Set the rack height at about mid-sternum (slightly too low is safer than too high). Face the bar, unrack with BOTH feet under the bar (never a lunge) and a tight torso, and take just one step back (not 3-4). ALWAYS step back out of the rack and NEVER step backwards to re-rack; walk forward until the bar touches the uprights (not aiming straight for the hooks).
- document_gaps: Many recorded squat clips start after the walkout or end before re-racking, or crop the rack out of frame. Mark `cannot_assess` for any part not shown on video.
- coaching_cues: Lower the hooks to mid-sternum so you do not tiptoe under heavy load, tighten your back before lifting off with both feet squarely beneath the bar, take one crisp step back, and finish by walking forward into the uprights.

### KNEEOUT-01
- name: Knees Shoved Out Parallel to Feet
- active: true
- category: Not Assessable (Side View)
- side_view_status: not_assessable
- source: Ref p. 14; Ref p. 22 (Figure 2-13); Ref p. 33; Ref p. 35 (Knee position)
- required_evidence: front_or_rear_view_required
- document_standard: Knees must be shoved out so the thighs remain parallel to the feet (~30° toe-out) to stretch the adductors and allow full depth. The document calls failure to shove knees out the most common cause of squatting high.
- document_gaps: Medial/lateral knee tracking (valgus or caving in) cannot be measured from a 2D side-view camera. Always return `cannot_assess` from a side-view clip.
- coaching_cues: Film a second clip from a front or 45-degree rear angle to check knees tracking out parallel to your toes.

### STANCE-01
- name: Stance Width and Toe-Out Angle
- active: true
- category: Not Assessable (Side View)
- side_view_status: not_assessable
- source: Ref p. 14; Ref pp. 19-20 (Figure 2-12); Ref p. 32; Ref p. 35 (Stance)
- required_evidence: front_or_rear_view_required
- document_standard: Heels about shoulder-width apart with toes pointed out about 30 degrees (too wide stretches adductors out early; too narrow jams thighs against the belly).
- document_gaps: Distance between heels and toe-out angle in the ground plane cannot be seen from a side-view camera. Always return `cannot_assess` from a side-view clip.
- coaching_cues: Record from the front, back, or slightly above/behind to verify shoulder-width heels and ~30° toe-out.

### GRIP-01
- name: Grip Width, Thumbs on Top, Straight Wrists and Chalk
- active: true
- category: Not Assessable (Side View)
- side_view_status: not_assessable
- source: Ref pp. 26-29 (Figures 2-17, 2-18)
- required_evidence: rear_view_required
- document_standard: Chalk hands; take an even grip measured from bar markings (between 16-17 in outer knurl and 32 in finger marks on a standard power bar); place thumbs on top of the bar with wrists straight in line with forearms; crank elbows up to trap the bar against the back.
- document_gaps: Grip symmetry, thumb placement, bar markings, and chalk cannot be observed from a side view (wrist/elbow angle may occasionally peek past the plate, but rarely reliably). Always return `cannot_assess` from a side-view clip.
- coaching_cues: Check grip symmetry and thumb-over-bar wrist alignment with a rear-view photo or video during setup.

### BREATH-01
- name: Big Breath and Hold (Valsalva / Bracing)
- active: true
- category: Not Assessable (Side View)
- side_view_status: not_assessable
- source: Ref p. 32
- required_evidence: internal_bracing_not_visible
- document_standard: Take a big breath and hold it before descending into each rep to stabilize the trunk.
- document_gaps: Internal breath holding and trunk bracing pressure cannot be verified reliably from silent video. Always return `cannot_assess`.
- coaching_cues: Before initiating each rep, take a big breath, hold it tight through the entire descent and drive up, and reset between reps at the top.
