import React, { useEffect, useState } from 'react'
import { ChevronDown, RefreshCw, RotateCcw, Save } from 'lucide-react'
import { ExpandableRef, ExpandableText } from './ExpandableText'
import type { SkillPayload } from '../types'

interface Props {
  skill: SkillPayload | null
  hasActiveJob: boolean
  onSaveSkill: (rawMarkdown: string, reassess: boolean) => Promise<void>
  onResetSkill: () => Promise<void>
  busy: boolean
}

function sideViewLabel(status: string): string {
  if (status === 'assessable') return 'Side view'
  if (status === 'partial') return 'Partial'
  if (status === 'requires_context') return 'If visible'
  return 'Not side view'
}

export const SkillEditor: React.FC<Props> = ({
  skill,
  hasActiveJob,
  onSaveSkill,
  onResetSkill,
  busy,
}) => {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const [dirty, setDirty] = useState(false)

  useEffect(() => {
    if (skill) {
      setDraft(skill.raw_markdown)
      setDirty(false)
    }
  }, [skill])

  if (!skill) {
    return (
      <div className="card" style={{ padding: 28, textAlign: 'center', color: 'var(--ink-muted)' }}>
        Loading rulebook…
      </div>
    )
  }

  return (
    <div className="skill-shell">
      <div className="card skill-head">
        <div>
          <h2>Low-Bar Squat Rulebook</h2>
          <p>
            Ref pp. 1–35 from <span className="mono">Document_for_skill.pdf</span> ·{' '}
            {skill.active_rule_count} active criteria
          </p>
          <p style={{ marginTop: 4, fontSize: 12, color: 'var(--ink-muted)' }}>
            Returns <strong>Cannot assess</strong> whenever the document or video lacks enough
            evidence; internal tracking heuristics are kept separate from PDF rules.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <button
            className={`btn btn-sm ${editing ? 'btn-primary' : ''}`}
            onClick={() => setEditing((e) => !e)}
          >
            {editing ? 'View rules' : 'Edit rulebook'}
          </button>
          <button className="btn btn-sm" disabled={busy} onClick={onResetSkill}>
            <RotateCcw size={12} /> Reset
          </button>
        </div>
      </div>

      {editing ? (
        <div className="card skill-editor-card">
          <textarea
            className="skill-editor"
            value={draft}
            onChange={(e) => {
              setDraft(e.target.value)
              setDirty(e.target.value !== skill.raw_markdown)
            }}
          />
          <div className="sticky-save">
            <span style={{ fontSize: 12, color: 'var(--ink-muted)' }}>
              {dirty ? 'Unsaved edits' : 'Saved'}
            </span>
            <div style={{ display: 'flex', gap: 8 }}>
              <button
                className="btn btn-sm"
                disabled={busy || !dirty}
                onClick={() => onSaveSkill(draft, false)}
              >
                <Save size={12} /> Save
              </button>
              {hasActiveJob && (
                <button
                  className="btn btn-sm btn-primary"
                  disabled={busy}
                  onClick={() => onSaveSkill(draft, true)}
                >
                  <RefreshCw size={12} /> Save &amp; re-assess
                </button>
              )}
            </div>
          </div>
        </div>
      ) : (
        <div className="card rule-accordion">
          {skill.rules.map((r) => (
            <details key={r.id} className={`rule-acc-item ${r.active ? '' : 'inactive'}`}>
              <summary>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                  <span
                    className={`sdot ${
                      r.side_view_status === 'assessable'
                        ? 'meets_standard'
                        : 'cannot_assess'
                    }`}
                  />
                  <span style={{ fontWeight: 550 }}>{r.name}</span>
                  <span className="mono" style={{ fontSize: 11.5, color: 'var(--ink-muted)' }}>
                    {r.source.split(';')[0].replace(/\s*\([^)]*\)/g, '').trim()}
                  </span>
                </div>
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 8,
                    fontSize: 12,
                    color: 'var(--ink-muted)',
                    whiteSpace: 'nowrap',
                  }}
                >
                  <span>{r.active ? sideViewLabel(r.side_view_status) : 'Inactive'}</span>
                  <ChevronDown size={14} />
                </div>
              </summary>
              <div className="rule-acc-body">
                <div className="mono" style={{ fontSize: 11.5, color: 'var(--ink-muted)' }}>
                  <ExpandableRef source={r.source} prefix="Source: " resetKey={r.id} />
                </div>
                <div>
                  <ExpandableText text={r.document_standard} maxChars={200} />
                </div>
                {r.document_gaps && (
                  <div style={{ fontSize: 12, color: 'var(--ink-muted)' }}>
                    <strong>Note:</strong>{' '}
                    <ExpandableText text={r.document_gaps} maxChars={155} />
                  </div>
                )}
              </div>
            </details>
          ))}
        </div>
      )}
    </div>
  )
}
