import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  ChevronLeft,
  ChevronRight,
  Check,
  Film,
  Minus,
  Play,
  RefreshCw,
  Upload,
} from 'lucide-react'
import { ExpandableRef } from './components/ExpandableText'
import { SkillEditor } from './components/SkillEditor'
import { VideoOverlayPlayer } from './components/VideoOverlayPlayer'
import type {
  Finding,
  HealthInfo,
  JobResult,
  JobStatus,
  SampleItem,
  SkillPayload,
} from './types'

const STAGES = [
  { key: 'validating', label: 'Checking video format and length' },
  { key: 'preparing', label: 'Preparing video playback' },
  { key: 'tracking_pose', label: 'Tracking body landmarks' },
  { key: 'tracking_bar', label: 'Tracking barbell path' },
  { key: 'measuring', label: 'Finding repetitions and angles' },
  { key: 'assessing', label: 'Assessing against the rulebook' },
]

function verdictLabel(v: string): string {
  if (v === 'meets_standard') return 'Meets standard'
  if (v === 'does_not_meet_standard') return 'Does not meet'
  if (v === 'removed_or_inactive') return 'Inactive'
  return 'Cannot assess'
}

function findingKey(f: Finding): string {
  return `${f.rep_number ?? 'set'}::${f.criterion_id}`
}

export default function App() {
  const [tab, setTab] = useState<'analyze' | 'skill'>('analyze')
  const [health, setHealth] = useState<HealthInfo | null>(null)
  const [skill, setSkill] = useState<SkillPayload | null>(null)
  const [samples, setSamples] = useState<SampleItem[]>([])

  const [dragging, setDragging] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [jobStatus, setJobStatus] = useState<JobStatus | null>(null)
  const [result, setResult] = useState<JobResult | null>(null)

  const [viewMode, setViewMode] = useState<'matrix' | 'rep' | 'limits'>('matrix')
  const [selectedRep, setSelectedRep] = useState<number>(1)
  const [selectedKey, setSelectedKey] = useState<string | null>(null)
  const [seekTarget, setSeekTarget] = useState<{ frameIndex: number; nonce: number } | null>(null)

  const [busyAction, setBusyAction] = useState(false)
  const [elapsedSec, setElapsedSec] = useState(0)
  const [toast, setToast] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const lastActiveStageRef = useRef<number>(0)

  const jobId = jobStatus?.job_id ?? null
  const jobState = jobStatus?.status ?? null

  useEffect(() => {
    if (!jobId || (jobState !== 'queued' && jobState !== 'processing')) return
    setElapsedSec(0)
    const start = Date.now()
    const id = setInterval(() => {
      setElapsedSec(Math.floor((Date.now() - start) / 1000))
    }, 1000)
    return () => clearInterval(id)
  }, [jobId, jobState])

  const showToast = (msg: string) => {
    setToast(msg)
    setTimeout(() => setToast(null), 3500)
  }

  const refreshMeta = async () => {
    try {
      const [h, s, sm] = await Promise.all([
        fetch('/api/health').then((r) => r.json()),
        fetch('/api/skill').then((r) => r.json()),
        fetch('/api/samples').then((r) => r.json()),
      ])
      setHealth(h)
      setSkill(s)
      setSamples(sm.samples || [])
    } catch {
      // backend starting
    }
  }

  useEffect(() => {
    refreshMeta()
  }, [])

  // Auto-select the first issue needing attention whenever a new result arrives
  const autoSelectDefault = (data: JobResult) => {
    const repItems = (data.report.findings || []).filter((f) => f.rep_number !== null)
    const firstFail = repItems.find((f) => f.verdict === 'does_not_meet_standard')
    const pick = firstFail || repItems[0] || (data.report.findings || [])[0] || null
    if (pick) {
      setSelectedKey(findingKey(pick))
      if (pick.rep_number !== null) setSelectedRep(pick.rep_number)
      if (pick.frame_index !== null) {
        setSeekTarget({ frameIndex: pick.frame_index, nonce: Date.now() })
      }
    } else {
      setSelectedKey(null)
    }
    setViewMode(repItems.length > 0 ? 'matrix' : 'limits')
  }

  useEffect(() => {
    if (!jobStatus || jobStatus.status === 'completed' || jobStatus.status === 'failed') return
    const timer = setInterval(async () => {
      try {
        const res = await fetch(`/api/jobs/${jobStatus.job_id}/status`)
        const st: JobStatus = await res.json()
        setJobStatus(st)
        if (st.status === 'completed') {
          const full: JobResult = await fetch(`/api/jobs/${st.job_id}`).then((r) => r.json())
          setResult(full)
          autoSelectDefault(full)
        }
      } catch {
        // retry
      }
    }, 650)
    return () => clearInterval(timer)
  }, [jobStatus])

  const startUpload = async (file: File) => {
    setUploadError(null)
    setResult(null)
    setUploading(true)
    try {
      const fd = new FormData()
      fd.append('file', file)
      const res = await fetch('/api/analyze', { method: 'POST', body: fd })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Upload failed.')
      setJobStatus({
        job_id: data.job_id,
        status: 'queued',
        stage: 'queued',
        message: 'Upload complete. Starting analysis…',
        error: null,
      })
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Upload failed.')
    } finally {
      setUploading(false)
    }
  }

  const startSample = async (filename: string) => {
    setUploadError(null)
    setResult(null)
    try {
      const res = await fetch(`/api/analyze-sample/${encodeURIComponent(filename)}`, {
        method: 'POST',
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Could not start sample.')
      setJobStatus({
        job_id: data.job_id,
        status: 'queued',
        stage: 'queued',
        message: 'Starting analysis…',
        error: null,
      })
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Could not run sample.')
    }
  }

  const handleSaveSkill = async (rawMarkdown: string, reassess: boolean) => {
    setBusyAction(true)
    try {
      const res = await fetch('/api/skill', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ raw_markdown: rawMarkdown }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Could not save rulebook.')
      await refreshMeta()
      if (reassess && result) {
        const rr = await fetch(`/api/jobs/${result.job_id}/reassess`, { method: 'POST' })
        if (!rr.ok) throw new Error('Re-assessment failed.')
        const updated: JobResult = await rr.json()
        setResult(updated)
        setTab('analyze')
        autoSelectDefault(updated)
        showToast(`Updated — ${updated.rulebook_diff.length} finding(s) changed.`)
      } else {
        showToast('Rulebook saved.')
      }
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Error saving rulebook.')
    } finally {
      setBusyAction(false)
    }
  }

  const handleResetSkill = async () => {
    setBusyAction(true)
    try {
      await fetch('/api/skill/reset', { method: 'POST' })
      await refreshMeta()
      showToast('Restored default rulebook.')
    } finally {
      setBusyAction(false)
    }
  }

  const handleReassessCurrent = async () => {
    if (!result) return
    setBusyAction(true)
    try {
      const res = await fetch(`/api/jobs/${result.job_id}/reassess`, { method: 'POST' })
      if (!res.ok) throw new Error('Re-assess failed.')
      const updated: JobResult = await res.json()
      setResult(updated)
      await refreshMeta()
      showToast(`Re-assessed (${updated.rulebook_diff.length} change(s)).`)
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Re-assess failed.')
    } finally {
      setBusyAction(false)
    }
  }

  const handleCalibrateBar = async (x: number, y: number, frameIndex: number) => {
    if (!result) return
    setBusyAction(true)
    try {
      const res = await fetch(`/api/jobs/${result.job_id}/retrack-bar`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ x, y, frame_index: frameIndex }),
      })
      if (!res.ok) throw new Error('Bar update failed.')
      const updated: JobResult = await res.json()
      setResult(updated)
      showToast('Bar position updated.')
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Bar calibration failed.')
    } finally {
      setBusyAction(false)
    }
  }

  const findings: Finding[] = result?.report.findings || []
  const repNumbers = useMemo(() => (result?.analysis.reps || []).map((r) => r.rep_number), [result])
  const repFindings = useMemo(() => findings.filter((f) => f.rep_number !== null), [findings])
  const setFindings = useMemo(() => findings.filter((f) => f.rep_number === null), [findings])

  // Group rep findings into clean Criterion x Rep matrix rows
  const matrixRows = useMemo(() => {
    const order: string[] = []
    const byId = new Map<string, { id: string; name: string; cells: Record<number, Finding> }>()
    for (const f of repFindings) {
      let row = byId.get(f.criterion_id)
      if (!row) {
        row = { id: f.criterion_id, name: f.criterion_name, cells: {} }
        byId.set(f.criterion_id, row)
        order.push(f.criterion_id)
      }
      if (f.rep_number !== null) row.cells[f.rep_number] = f
    }
    return order.map((id) => {
      const row = byId.get(id)!
      const vals = Object.values(row.cells)
      const passCount = vals.filter((x) => x.verdict === 'meets_standard').length
      const assessableCount = vals.filter((x) => x.verdict !== 'cannot_assess').length
      return { ...row, passCount, assessableCount, total: vals.length }
    })
  }, [repFindings])

  const activeFinding: Finding | null = useMemo(() => {
    if (!findings.length) return null
    return findings.find((f) => findingKey(f) === selectedKey) || repFindings[0] || findings[0]
  }, [findings, repFindings, selectedKey])

  const activeIndex = useMemo(
    () => (activeFinding ? repFindings.findIndex((f) => findingKey(f) === findingKey(activeFinding)) : -1),
    [activeFinding, repFindings]
  )

  const selectFinding = (f: Finding) => {
    setSelectedKey(findingKey(f))
    if (f.rep_number !== null) setSelectedRep(f.rep_number)
    if (f.frame_index !== null) {
      setSeekTarget({ frameIndex: f.frame_index, nonce: Date.now() })
    }
  }

  const stepFinding = (delta: number) => {
    if (!repFindings.length) return
    const nextIdx = activeIndex < 0 ? 0 : (activeIndex + delta + repFindings.length) % repFindings.length
    selectFinding(repFindings[nextIdx])
  }

  // Left / Right keyboard navigation through rep findings
  useEffect(() => {
    if (!result || tab !== 'analyze') return
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLInputElement) return
      if (e.key === 'ArrowRight') stepFinding(1)
      if (e.key === 'ArrowLeft') stepFinding(-1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const counts = useMemo(
    () =>
      findings.reduce(
        (acc, f) => {
          if (f.verdict === 'meets_standard') acc.meets++
          else if (f.verdict === 'does_not_meet_standard') acc.fails++
          else acc.unknown++
          return acc
        },
        { meets: 0, fails: 0, unknown: 0 }
      ),
    [findings]
  )

  const currentRepList = useMemo(
    () => repFindings.filter((f) => f.rep_number === selectedRep),
    [repFindings, selectedRep]
  )

  const stageKey = jobStatus?.stage === 'vision_check' ? 'measuring' : jobStatus?.stage
  const rawStageIdx = stageKey ? STAGES.findIndex((s) => s.key === stageKey) : -1
  if (rawStageIdx >= 0) lastActiveStageRef.current = rawStageIdx
  const isJobFailed = jobStatus?.status === 'failed'
  const activeStageIdx = isJobFailed
    ? lastActiveStageRef.current
    : rawStageIdx >= 0
      ? rawStageIdx
      : 0
  const progressPct =
    jobStatus?.status === 'completed'
      ? 100
      : Math.max(8, Math.round(((activeStageIdx + 0.5) / STAGES.length) * 100))
  const elapsedLabel = `${Math.floor(elapsedSec / 60)}:${String(elapsedSec % 60).padStart(2, '0')}`
  const commonSample = samples.find((s) => s.filename.includes('common')) || samples[0]

  return (
    <div>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand" onClick={() => setTab('analyze')}>
            <div className="brand-mark" aria-hidden="true">
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
                <line x1="8" y1="1.75" x2="8" y2="12.25" stroke="currentColor" strokeWidth="1.4" strokeDasharray="1.8 1.6" strokeLinecap="round" opacity="0.72" />
                <circle cx="8" cy="5.2" r="2.75" fill="currentColor" />
                <path d="M5.4 13.75H10.6L8 10.95L5.4 13.75Z" fill="currentColor" opacity="0.9" />
              </svg>
            </div>
            <span>RepCheck</span>
          </div>
          <nav className="segmented top-nav">
            <button
              className={`seg-btn ${tab === 'analyze' ? 'active' : ''}`}
              onClick={() => setTab('analyze')}
            >
              <Film size={13} /> Analyze
            </button>
            <button
              className={`seg-btn ${tab === 'skill' ? 'active' : ''}`}
              onClick={() => setTab('skill')}
            >
              <BookOpen size={13} /> Rulebook
            </button>
          </nav>
        </div>
      </header>

      {toast && <div className="toast">{toast}</div>}

      <main className="container">
        {tab === 'skill' ? (
          <SkillEditor
            skill={skill}
            hasActiveJob={Boolean(result)}
            onSaveSkill={handleSaveSkill}
            onResetSkill={handleResetSkill}
            busy={busyAction}
          />
        ) : result ? (
          /* -------------------- RESULTS (Single-Screen Matrix + Inspector) -------------------- */
          <div className="fade-in">
            {health && !health.groq_configured && (
              <div className="notice">
                <AlertTriangle size={14} style={{ flexShrink: 0, marginTop: 2 }} />
                <span>
                  Running in fallback mode (<code className="mono">GROQ_API_KEY</code> not set in{' '}
                  <code className="mono">.env</code>).
                </span>
              </div>
            )}

            <section className="card summary-strip">
              <div className="summary-main">
                <div className="summary-headline">
                  <h2>
                    {repNumbers.length} rep{repNumbers.length === 1 ? '' : 's'} analyzed
                  </h2>
                  <div className="summary-pills">
                    <span className="meta-chip">
                      <span className="sdot meets_standard" />
                      {counts.meets} meets
                    </span>
                    <span className="meta-chip">
                      <span className="sdot does_not_meet_standard" />
                      {counts.fails} needs work
                    </span>
                    <span className="meta-chip">
                      <span className="sdot cannot_assess" />
                      {counts.unknown} can&apos;t assess
                    </span>
                    <span className="meta-chip muted">
                      quality: {result.analysis.video_usability}
                    </span>
                  </div>
                </div>
                <p>{result.report.overall_summary}</p>
                {result.report.top_priority_cue && (
                  <div className="summary-next">
                    <strong>Next step:</strong> {result.report.top_priority_cue}
                  </div>
                )}
              </div>
              <div className="summary-actions">
                <button
                  className="btn btn-sm"
                  disabled={busyAction}
                  onClick={handleReassessCurrent}
                >
                  <RefreshCw size={12} /> Re-assess
                </button>
                <button
                  className="btn btn-sm"
                  onClick={() => {
                    setResult(null)
                    setJobStatus(null)
                    setSelectedKey(null)
                  }}
                >
                  <Upload size={12} /> New video
                </button>
              </div>
            </section>

            {(result.analysis.style_warning || result.report.style_context_note) && (
              <div className="notice">
                <AlertTriangle size={14} style={{ flexShrink: 0, marginTop: 2 }} />
                <span>{result.report.style_context_note || result.analysis.style_warning}</span>
              </div>
            )}

            {result.analysis.usability_issues.length > 0 && (
              <div className="notice">
                <AlertTriangle size={14} style={{ flexShrink: 0, marginTop: 2 }} />
                <span>{result.analysis.usability_issues.join(' ')}</span>
              </div>
            )}

            {result.rulebook_diff && result.rulebook_diff.length > 0 && (
              <div className="notice">
                <div>
                  <strong>Rulebook edit changed {result.rulebook_diff.length} finding(s):</strong>
                  <div className="diff-list">
                    {result.rulebook_diff.map((d, i) => (
                      <div key={i} className="diff-row">
                        <span>
                          {d.rep_number ? `Rep ${d.rep_number}` : 'Set'} · {d.criterion_name}
                        </span>
                        <span>{verdictLabel(d.before_verdict)}</span>
                        <ArrowRight size={11} />
                        <strong>{verdictLabel(d.after_verdict)}</strong>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}

            <div className="workspace">
              <div className="video-col">
                <VideoOverlayPlayer
                  result={result}
                  focusCriterion={activeFinding?.criterion_id || null}
                  seekTarget={seekTarget}
                  onCalibrateBar={handleCalibrateBar}
                  calibratingBusy={busyAction}
                />
              </div>

              <div className="review-col">
                {/* View mode underline tabs */}
                <div className="review-toolbar">
                  <div className="underline-tabs" role="tablist">
                    <button
                      role="tab"
                      aria-selected={viewMode === 'matrix'}
                      className={`utab ${viewMode === 'matrix' ? 'active' : ''}`}
                      onClick={() => setViewMode('matrix')}
                    >
                      Overview
                    </button>
                    <button
                      role="tab"
                      aria-selected={viewMode === 'rep'}
                      className={`utab ${viewMode === 'rep' ? 'active' : ''}`}
                      onClick={() => setViewMode('rep')}
                    >
                      By rep
                    </button>
                    <button
                      role="tab"
                      aria-selected={viewMode === 'limits'}
                      className={`utab ${viewMode === 'limits' ? 'active' : ''}`}
                      onClick={() => setViewMode('limits')}
                    >
                      Side-view limits
                      <span className="utab-count mono">{setFindings.length}</span>
                    </button>
                  </div>

                  {viewMode !== 'limits' && (
                    <div className="tiny-legend">
                      <span className="legend-item">
                        <span className="sdot meets_standard" /> Meets
                      </span>
                      <span className="legend-item">
                        <span className="sdot does_not_meet_standard" /> Fix
                      </span>
                      <span className="legend-item">
                        <span className="sdot cannot_assess" /> Unclear
                      </span>
                    </div>
                  )}
                </div>

                {/* OVERVIEW: Compact Criterion x Rep Matrix */}
                {viewMode === 'matrix' && matrixRows.length > 0 && (
                  <div className="card matrix-card">
                    <table className="matrix-table">
                      <thead>
                        <tr>
                          <th>Check</th>
                          {repNumbers.map((rn) => (
                            <th key={rn} className="rep-col">
                              R{rn}
                            </th>
                          ))}
                          <th style={{ textAlign: 'right' }}>Score</th>
                        </tr>
                      </thead>
                      <tbody>
                        {matrixRows.map((row) => {
                          const rowActive = activeFinding?.criterion_id === row.id
                          return (
                            <tr key={row.id} className={rowActive ? 'row-selected' : ''}>
                              <td>
                                <button
                                  className="crit-name-btn"
                                  onClick={() => {
                                    const first = Object.values(row.cells)[0]
                                    if (first) selectFinding(first)
                                  }}
                                >
                                  {row.name}
                                </button>
                              </td>
                              {repNumbers.map((rn) => {
                                const cell = row.cells[rn]
                                if (!cell) {
                                  return (
                                    <td key={rn} className="rep-col">
                                      —
                                    </td>
                                  )
                                }
                                const sel = activeFinding && findingKey(activeFinding) === findingKey(cell)
                                return (
                                  <td key={rn} className="rep-col">
                                    <button
                                      className={`cell-btn ${sel ? 'selected' : ''}`}
                                      title={`Rep ${rn} · ${row.name}: ${verdictLabel(cell.verdict)}`}
                                      onClick={() => selectFinding(cell)}
                                    >
                                      <span className={`sdot ${cell.verdict}`} />
                                    </button>
                                  </td>
                                )
                              })}
                              <td className="score-text mono">
                                {row.assessableCount > 0 ? (
                                  <span className="score-wrap">
                                    <span className="score-bar" aria-hidden="true">
                                      <span
                                        className="score-bar-fill"
                                        style={{
                                          width: `${Math.round((row.passCount / row.assessableCount) * 100)}%`,
                                          background:
                                            row.passCount === row.assessableCount
                                              ? 'var(--pass-dot)'
                                              : row.passCount === 0
                                                ? 'var(--fail-dot)'
                                                : 'var(--ink)',
                                        }}
                                      />
                                    </span>
                                    <span>
                                      {row.passCount}/{row.assessableCount}
                                    </span>
                                  </span>
                                ) : (
                                  'N/A'
                                )}
                              </td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>
                )}

                {/* BY REP: Compact single-line list for ONE rep */}
                {viewMode === 'rep' && (
                  <div>
                    <div className="rep-strip-wrap">
                      <div className="segmented rep-segmented">
                        {repNumbers.map((rn) => (
                          <button
                            key={rn}
                            className={`seg-btn ${selectedRep === rn ? 'active' : ''}`}
                            onClick={() => {
                              setSelectedRep(rn)
                              const first = repFindings.find((f) => f.rep_number === rn)
                              if (first) selectFinding(first)
                            }}
                          >
                            Rep {rn}
                          </button>
                        ))}
                      </div>
                    </div>
                    <div className="card row-list">
                      {currentRepList.map((f) => {
                        const sel = activeFinding && findingKey(activeFinding) === findingKey(f)
                        return (
                          <button
                            key={findingKey(f)}
                            className={`list-row ${sel ? 'selected' : ''}`}
                            onClick={() => selectFinding(f)}
                          >
                            <span className="list-row-left">
                              <span className={`sdot ${f.verdict}`} />
                              <span style={{ fontWeight: 550 }}>{f.criterion_name}</span>
                            </span>
                            <span className="list-row-right">
                              <span>{verdictLabel(f.verdict)}</span>
                              <ChevronRight size={13} />
                            </span>
                          </button>
                        )
                      })}
                    </div>
                  </div>
                )}

                {/* SIDE-VIEW LIMITS */}
                {viewMode === 'limits' && (
                  <div className="card">
                    {setFindings.length === 0 ? (
                      <div style={{ padding: 18, color: 'var(--ink-muted)', fontSize: 13 }}>
                        No set-level blind spots reported.
                      </div>
                    ) : (
                      setFindings.map((f) => (
                        <div key={f.criterion_id} className="limits-row">
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                            <strong>{f.criterion_name}</strong>
                            <span className={`status-inline ${f.verdict}`}>
                              <span className={`sdot ${f.verdict}`} />
                              {verdictLabel(f.verdict)}
                            </span>
                          </div>
                          <div className="mono" style={{ fontSize: 11.5, color: 'var(--ink-muted)', marginTop: 2 }}>
                            {f.source_ref}
                          </div>
                          <p>{f.explanation}</p>
                          {f.actionable_feedback && (
                            <p style={{ color: 'var(--ink)' }}>
                              <strong>Feedback:</strong> {f.actionable_feedback}
                            </p>
                          )}
                        </div>
                      ))
                    )}
                  </div>
                )}

                {/* SINGLE FOCUSED INSPECTOR (zero scroll fatigue!) */}
                {viewMode !== 'limits' && activeFinding && (
                  <article key={findingKey(activeFinding)} className="card inspector card-swap">
                    <div className="inspector-head">
                      <div className="inspector-heading">
                        {activeFinding.rep_number !== null && (
                          <span className="inspector-eyebrow mono">
                            Rep {activeFinding.rep_number}
                          </span>
                        )}
                        <div className="inspector-title">{activeFinding.criterion_name}</div>
                      </div>
                      <div className="inspector-badges">
                        {activeFinding.frame_index !== null &&
                          activeFinding.timestamp_sec !== null && (
                            <button
                              type="button"
                              className="frame-pill mono"
                              onClick={() =>
                                setSeekTarget({
                                  frameIndex: activeFinding.frame_index!,
                                  nonce: Date.now(),
                                })
                              }
                            >
                              <Play size={9} fill="currentColor" />
                              {activeFinding.timestamp_sec.toFixed(2)}s · F
                              {activeFinding.frame_index}
                            </button>
                          )}
                        <span className={`status-inline ${activeFinding.verdict}`}>
                          <span className={`sdot ${activeFinding.verdict}`} />
                          {verdictLabel(activeFinding.verdict)}
                        </span>
                      </div>
                    </div>

                    <div className="inspector-facts">
                      {activeFinding.measurement && (
                        <div className="fact-row">
                          <span className="micro-label">Measurement</span>
                          <span className="fact-value mono">{activeFinding.measurement}</span>
                        </div>
                      )}
                      {activeFinding.source_ref && (
                        <div className="fact-row">
                          <span className="micro-label">Source</span>
                          <span className="fact-value mono muted">
                            <ExpandableRef
                              source={activeFinding.source_ref}
                              resetKey={findingKey(activeFinding)}
                            />
                          </span>
                        </div>
                      )}
                    </div>

                    <div className="inspector-body">
                      <div className="inspector-section">
                        <span className="micro-label">Assessment</span>
                        <p>{activeFinding.explanation}</p>
                      </div>
                      {activeFinding.actionable_feedback && (
                        <div className="inspector-feedback">
                          <span className="micro-label">Feedback</span>
                          <p>{activeFinding.actionable_feedback}</p>
                        </div>
                      )}
                      {activeFinding.uncertainty && (
                        <div className="inspector-caveat">
                          <span className="micro-label">Note</span>
                          <span>{activeFinding.uncertainty}</span>
                        </div>
                      )}
                    </div>

                    {repFindings.length > 1 && (
                      <div className="inspector-nav">
                        <button className="btn btn-sm btn-ghost" onClick={() => stepFinding(-1)}>
                          <ChevronLeft size={14} /> Prev <kbd className="kbd">←</kbd>
                        </button>
                        <div className="step-meter">
                          <span className="mono">
                            {activeIndex >= 0 ? activeIndex + 1 : 1} / {repFindings.length}
                          </span>
                          <span className="step-bar" aria-hidden="true">
                            <span
                              className="step-bar-fill"
                              style={{
                                width: `${Math.round((((activeIndex >= 0 ? activeIndex : 0) + 1) / repFindings.length) * 100)}%`,
                              }}
                            />
                          </span>
                        </div>
                        <button className="btn btn-sm btn-ghost" onClick={() => stepFinding(1)}>
                          <kbd className="kbd">→</kbd> Next <ChevronRight size={14} />
                        </button>
                      </div>
                    )}
                  </article>
                )}
              </div>
            </div>
          </div>
        ) : jobStatus && jobStatus.status !== 'completed' ? (
          /* -------------------- PROCESSING -------------------- */
          <section className="card processing-card fade-in">
            <div className="proc-head">
              <div>
                <h2>{isJobFailed ? 'Analysis failed' : 'Analyzing your squat'}</h2>
                <p>
                  {isJobFailed
                    ? `Stopped at step ${activeStageIdx + 1} of ${STAGES.length}`
                    : `Step ${Math.min(activeStageIdx + 1, STAGES.length)} of ${STAGES.length}`}
                </p>
              </div>
              {!isJobFailed && (
                <span className="proc-timer mono" aria-label="Elapsed time">
                  {elapsedLabel}
                </span>
              )}
            </div>

            {!isJobFailed && (
              <div className="progress-track">
                <div className="progress-fill" style={{ width: `${progressPct}%` }} />
              </div>
            )}

            <ol className="timeline">
              {STAGES.map((st, idx) => {
                const isDone =
                  jobStatus.status === 'completed' || (activeStageIdx > idx && !isJobFailed)
                const isActive = !isJobFailed && idx === activeStageIdx && rawStageIdx >= 0
                const isFailed = isJobFailed && idx === activeStageIdx
                const isQueued = !isDone && !isActive && !isFailed
                const lineDone = activeStageIdx > idx && !isJobFailed
                const stateCls = isDone
                  ? 'done'
                  : isFailed
                    ? 'failed'
                    : isActive
                      ? 'active'
                      : 'pending'
                return (
                  <li key={st.key} className={`tl-item ${stateCls}`}>
                    <div className="tl-track" aria-hidden="true">
                      <span className="tl-node">
                        {isDone ? (
                          <Check size={12} strokeWidth={2.8} />
                        ) : isFailed ? (
                          <AlertTriangle size={11} strokeWidth={2.4} />
                        ) : isActive ? (
                          <span className="tl-dot-pulse" />
                        ) : (
                          <span className="tl-index mono">{idx + 1}</span>
                        )}
                      </span>
                      {idx < STAGES.length - 1 && (
                        <span className={`tl-line ${lineDone ? 'filled' : ''}`} />
                      )}
                    </div>
                    <div className="tl-content">
                      <div className="tl-label">{st.label}</div>
                      {isActive && jobStatus.message && (
                        <div className="tl-sub">{jobStatus.message}</div>
                      )}
                      {isFailed && (
                        <div className="tl-sub error">
                          {jobStatus.error || jobStatus.message}
                        </div>
                      )}
                      {isQueued && idx === 0 && rawStageIdx < 0 && (
                        <div className="tl-sub">{jobStatus.message}</div>
                      )}
                    </div>
                    <div className="tl-state">
                      {isDone ? 'Done' : isActive ? 'Running' : isFailed ? 'Error' : ''}
                    </div>
                  </li>
                )
              })}
            </ol>

            {isJobFailed && (
              <div className="proc-actions">
                <button className="btn btn-primary" onClick={() => setJobStatus(null)}>
                  Try another video
                </button>
              </div>
            )}
          </section>
        ) : (
          /* -------------------- UPLOAD HOME -------------------- */
          <section className="upload-shell fade-in">
            <div className="hero">
              <h1>Squat form feedback you can verify.</h1>
              <p>
                Upload a side-view barbell squat video to inspect tracked movement, rulebook
                citations, and clear next steps.
              </p>
            </div>

            <div
              className={`dropzone ${dragging ? 'dragging' : ''}`}
              onDragOver={(e) => {
                e.preventDefault()
                setDragging(true)
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e) => {
                e.preventDefault()
                setDragging(false)
                const file = e.dataTransfer.files?.[0]
                if (file) startUpload(file)
              }}
              onClick={() => fileInputRef.current?.click()}
            >
              <input
                ref={fileInputRef}
                type="file"
                accept="video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm,.m4v,.avi,.mkv"
                style={{ display: 'none' }}
                onChange={(e) => {
                  const file = e.target.files?.[0]
                  if (file) startUpload(file)
                }}
              />
              <span className="vf-corner tl" aria-hidden="true" />
              <span className="vf-corner tr" aria-hidden="true" />
              <span className="vf-corner bl" aria-hidden="true" />
              <span className="vf-corner br" aria-hidden="true" />
              <div className="dropzone-icon">
                <Upload size={22} strokeWidth={1.9} />
              </div>
              <h2>{uploading ? 'Uploading…' : 'Drop a side-view squat video'}</h2>
              <p>
                MP4, MOV, WebM, M4V, AVI, MKV · max {health?.max_upload_mb ?? 100} MB · max{' '}
                {health?.max_video_seconds ?? 90}s · multiple reps supported
              </p>
              <button
                type="button"
                className="btn btn-primary"
                disabled={uploading}
                onClick={(e) => {
                  e.stopPropagation()
                  fileInputRef.current?.click()
                }}
              >
                Choose video
              </button>
            </div>

            {uploadError && (
              <div className="notice error" style={{ marginBottom: 0 }}>
                <AlertTriangle size={14} />
                <span>{uploadError}</span>
              </div>
            )}

            {commonSample && (
              <>
                <div className="or-line">or</div>
                <div className="sample-row">
                  <span>No video handy?</span>
                  <button
                    className="btn btn-sm"
                    onClick={() => startSample(commonSample.filename)}
                  >
                    <Play size={11} fill="currentColor" /> Run common sample
                  </button>
                </div>
              </>
            )}

            <div className="card tips-card">
              <div className="tips-col">
                <h3>Recording requirements</h3>
                <ul className="tips-list">
                  <li style={{ display: 'flex', gap: 7 }}>
                    <Check size={13} color="var(--pass-dot)" style={{ flexShrink: 0, marginTop: 3 }} />
                    <span>Film directly from the side at hip height.</span>
                  </li>
                  <li style={{ display: 'flex', gap: 7 }}>
                    <Check size={13} color="var(--pass-dot)" style={{ flexShrink: 0, marginTop: 3 }} />
                    <span>Keep head, hips, knees, and feet inside frame.</span>
                  </li>
                  <li style={{ display: 'flex', gap: 7 }}>
                    <Check size={13} color="var(--pass-dot)" style={{ flexShrink: 0, marginTop: 3 }} />
                    <span>Use good lighting; avoid objects blocking plates.</span>
                  </li>
                </ul>
              </div>
              <div className="tips-col">
                <h3>Side-view limits</h3>
                <ul className="tips-list">
                  <li style={{ display: 'flex', gap: 7 }}>
                    <Check size={13} color="var(--pass-dot)" style={{ flexShrink: 0, marginTop: 3 }} />
                    <span>
                      <strong>Can assess:</strong> depth, bar path, back angle, hip drive, bottom
                      turnaround.
                    </span>
                  </li>
                  <li style={{ display: 'flex', gap: 7 }}>
                    <Minus size={13} color="var(--warn-dot)" style={{ flexShrink: 0, marginTop: 3 }} />
                    <span>
                      <strong>Cannot assess:</strong> stance width, toe-out angle, knees shoved out,
                      grip/wrists, breath hold.
                    </span>
                  </li>
                </ul>
              </div>
            </div>
          </section>
        )}
      </main>
    </div>
  )
}
