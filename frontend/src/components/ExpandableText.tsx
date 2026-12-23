import React, { useEffect, useState } from 'react'

interface RefProps {
  source: string
  prefix?: string
  resetKey?: string
}

/** Shows the primary reference citation by default, with a Show more toggle for the full list. */
export const ExpandableRef: React.FC<RefProps> = ({ source, prefix = '', resetKey }) => {
  const [expanded, setExpanded] = useState(false)

  useEffect(() => {
    setExpanded(false)
  }, [source, resetKey])

  if (!source) return null
  const parts = source
    .split(';')
    .map((p) => p.trim())
    .filter(Boolean)

  if (parts.length <= 1) {
    return (
      <span>
        {prefix}
        {source}
      </span>
    )
  }

  return (
    <span>
      {prefix}
      {expanded ? source : parts[0]}{' '}
      <button
        type="button"
        className="link-btn"
        style={{ fontSize: 'inherit', fontFamily: 'var(--font-sans)' }}
        onClick={(e) => {
          e.stopPropagation()
          setExpanded((v) => !v)
        }}
      >
        {expanded ? 'Show less' : `Show more (${parts.length - 1})`}
      </button>
    </span>
  )
}
