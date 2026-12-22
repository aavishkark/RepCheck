export interface HealthInfo {
  status: string
  app: string
  groq_configured: boolean
  text_model: string | null
  vision_model: string | null
  ffmpeg_available: boolean
  skill_hash: string
  active_rules: number
  max_upload_mb: number
  max_video_seconds: number
}

export interface LandmarkPoint {
  x: number
  y: number
  v: number
}

export interface BarPoint {
  x: number | null
  y: number | null
  confidence: number
  status: string
}

export interface TrackedFrame {
  frame_index: number
  orig_frame_index: number
  timestamp_sec: number
  landmarks: Record<string, LandmarkPoint> | null
  bar: BarPoint
}

export interface RepAnalysis {
  rep_number: number
  start_frame: number
  bottom_frame: number
  end_frame: number
  start_sec: number
  bottom_sec: number
  end_sec: number
  duration_ms: number
  segmentation_source: string
  visibility: {
    hip: number
    hip_status: string
    knee: number
    knee_status: string
    shoulder: number
    shoulder_status: string
    ankle: number
    ankle_status: string
    foot: number
    foot_status: string
    ear: number
    ear_status: string
    bar_confidence: number
    bar_coverage: number
  }
  measurements: {
    torso_length_px: number
    hip_below_knee_px: number | null
    hip_below_knee_torso_pct: number | null
    depth_preliminary: string
    back_angle_bottom_deg: number | null
    back_angle_early_ascent_deg: number | null
    back_angle_change_early_ascent_deg: number | null
    hip_angle_bottom_deg: number | null
    knee_angle_bottom_deg: number | null
    hip_rise_early_px: number | null
    shoulder_rise_early_px: number | null
    hip_vs_shoulder_rise_ratio: number | null
    bar_horizontal_drift_px: number | null
    bar_horizontal_drift_torso_pct: number | null
    bar_offset_from_midfoot_px: number | null
    bar_offset_from_midfoot_torso_pct: number | null
    bar_direction_bias: string | null
    midfoot_ref_px: { x: number; y: number } | null
    bottom_dwell_ms: number
    knee_past_toe_px: number | null
    knee_past_toe_torso_pct: number | null
    head_tilt_proxy_deg: number | null
    rom_px: number
  }
}

export interface Finding {
  rep_number: number | null
  criterion_id: string
  criterion_name: string
  source_ref: string
  verdict: 'meets_standard' | 'does_not_meet_standard' | 'cannot_assess'
  timestamp_sec: number | null
  frame_index: number | null
  measurement: string
  explanation: string
  actionable_feedback: string
  uncertainty: string
}

export interface GuardrailOverride {
  criterion_id: string
  rep: string
  action: string
  reason: string
}

export interface RuleDiffItem {
  rep_number: number | null
  criterion_id: string
  criterion_name: string
  before_verdict: string
  after_verdict: string
  before_source: string | null
  after_source: string | null
  after_explanation: string
}

export interface HeuristicEntry {
  value: number
  unit: string
  note: string
}

export interface JobResult {
  job_id: string
  original_filename: string
  was_transcoded: boolean
  video_url: string
  video_info: {
    src_fps: number
    eff_fps: number
    step: number
    src_width: number
    src_height: number
    width: number
    height: number
    src_frame_count: number
    duration_sec: number
  }
  bar_track_meta: {
    method: string
    calibrated_by_user: boolean
    seed_frame: number | null
    seed_norm: { x: number; y: number } | null
    note: string
  }
  skill_meta: {
    skill_id: string
    title: string
    skill_hash: string
    previous_skill_hash?: string
    active_rule_count: number
    total_rule_count: number
  }
  app_heuristics: Record<string, HeuristicEntry>
  analysis: {
    video_usability: 'good' | 'limited' | 'unsuitable'
    usability_issues: string[]
    dominant_side: 'left' | 'right'
    facing_direction: string
    median_torso_px: number
    median_shoulder_width_ratio: number
    pose_coverage: number
    avg_visibility: Record<string, number>
    bar_tracking: {
      method: string
      avg_confidence: number
      calibrated_by_user: boolean
      note: string
    }
    style_warning: string | null
    reps: RepAnalysis[]
  }
  vision_check: {
    ran: boolean
    model?: string
    reason?: string
    frames_inspected?: number[]
    latency_ms?: number
    observations?: Record<string, unknown>
  }
  report: {
    overall_summary: string
    top_priority_cue: string
    priority_source_ref: string
    style_context_note: string
    findings: Finding[]
    side_view_limitations: string[]
    guardrail_overrides?: GuardrailOverride[]
  }
  agent_meta: {
    mode: string
    model: string | null
    latency_ms: number
    prompt_tokens: number
    completion_tokens: number
    guardrail_overrides_count: number
    error?: string
  }
  total_pipeline_ms: number
  frames: TrackedFrame[]
  rulebook_diff: RuleDiffItem[]
}

export interface SkillRule {
  id: string
  name: string
  active: boolean
  category: string
  side_view_status: string
  source: string
  required_evidence: string[]
  document_standard: string
  document_gaps: string
  coaching_cues: string
  cited_pages: number[]
}

export interface SkillPayload {
  skill_hash: string
  meta: Record<string, string>
  raw_markdown: string
  rules: SkillRule[]
  active_rule_count: number
  valid_cited_pages: number[]
  app_heuristics: Record<string, HeuristicEntry>
}

export interface SampleItem {
  filename: string
  label: string
  size_mb: number
}

export interface JobStatus {
  job_id: string
  status: 'queued' | 'processing' | 'completed' | 'failed'
  stage: string
  message: string
  error: string | null
}
