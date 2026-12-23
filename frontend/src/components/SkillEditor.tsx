import React, { useEffect, useState } from 'react'
import { ChevronDown, RefreshCw, RotateCcw, Save } from 'lucide-react'
import { ExpandableRef } from './ExpandableText'
import type { SkillPayload } from '../types'

interface Props {
  skill: SkillPayload | null
  hasActiveJob: boolean
  onSaveSkill: (rawMarkdown: string, reassess: boolean) => Promise<void>
  onResetSkill: () => Promise<void>
  busy: boolean
}

function sideViewMeta(status: string): { label: string; tone: 'yes' | 'partial' | 'no' } {
  if (status === 'assessable') return { label: 'Side view', tone: 'yes' }
  if (status === 'partial') return { label: 'Partial', tone: 'partial' }
  if (status === 'requires_context') return { label: 'If visible', tone: 'partial' }
  return { label: 'Not side view', tone: 'no' }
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
  const [openIds, setOpenIds] = useState<Set<string>>(() => new Set())

  useEffect(() => {
    if (skill) {
      setDraft(skill.raw_markdown)
      setDirty(false)
    }
  }, [skill])

  const toggleRule = (id: string) => {
    setOpenIds((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  if (!skill) {
    return (
      <div className="card" style={{ padding: 28, textAlign: 'center', color: 'var(--ink-muted)' }}>
        Loading rulebook…
      </div>
    )
  }

  return (
    <div className="skill-shell fade-in">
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
          {skill.rules.map((r) => {
            const isOpen = openIds.has(r.id)
            const meta = sideViewMeta(r.side_view_status)
            return (
              <div
                key={r.id}
                className={`acc-item ${isOpen ? 'open' : ''} ${r.active ? '' : 'inactive'}`}
              >
                <button
                  type="button"
                  className="acc-trigger"
                  aria-expanded={isOpen}
                  onClick={() => toggleRule(r.id)}
                >
                  <span className="acc-trigger-left">
                    <span
                      className={`sdot ${
                        r.side_view_status === 'assessable'
                          ? 'meets_standard'
                          : 'cannot_assess'
                      }`}
                    />
                    <span className="acc-title">{r.name}</span>
                    <span className="acc-ref mono">
                      {r.source.split(';')[0].replace(/\s*\([^)]*\)/g, '').trim()}
                    </span>
                  </span>
                  <span className="acc-trigger-right">
                    <span className={`sv-pill ${r.active ? meta.tone : 'partial'}`}>
                      {r.active ? meta.label : 'Inactive'}
                    </span>
                    <span className="acc-chevron" aria-hidden="true">
                      <ChevronDown size={14} />
                    </span>
                  </span>
                </button>

                <div className="acc-collapse" aria-hidden={!isOpen}>
                  <div className="acc-inner">
                    <div className="acc-body">
                      <div className="acc-field">
                        <span className="micro-label">Source</span>
                        <span className="mono" style={{ fontSize: 11.5, color: 'var(--ink-secondary)' }}>
                          <ExpandableRef source={r.source} resetKey={r.id} />
                        </span>
                      </div>
                      <div className="acc-field">
                        <span className="micro-label">Standard</span>
                        <span className="acc-copy">{r.document_standard}</span>
                      </div>
                      {r.document_gaps && (
                        <div className="acc-note">
                          <span className="micro-label">Limit / note</span>
                          <span>{r.document_gaps}</span>
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
