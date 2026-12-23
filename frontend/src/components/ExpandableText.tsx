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

interface TextProps {
  text: string
  maxChars?: number
}

/** Collapses long prose gently at a word boundary with an inline Show more / Show less toggle. */
export const ExpandableText: React.FC<TextProps> = ({ text, maxChars = 155 }) => {
  const [expanded, setExpanded] = useState(false)

  useEffect(() => {
    setExpanded(false)
  }, [text])

  if (!text) return null
  if (text.length <= maxChars) return <>{text}</>

  const cut = text.lastIndexOf(' ', maxChars)
  const preview = text.slice(0, cut > maxChars * 0.55 ? cut : maxChars).trimEnd()

  return (
    <>
      {expanded ? text : `${preview}…`}{' '}
      <button
        type="button"
        className="link-btn"
        style={{ fontSize: 'inherit' }}
        onClick={(e) => {
          e.stopPropagation()
          setExpanded((v) => !v)
        }}
      >
        {expanded ? 'Show less' : 'Show more'}
      </button>
    </>
  )
}
