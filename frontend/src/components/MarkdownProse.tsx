import { Fragment, type ReactNode } from 'react'

/**
 * Dependency-free, XSS-safe Markdown subset renderer for DM narration prose.
 *
 * Supports paragraphs (blank-line separated), bullet lists (`- ` / `* ` lines,
 * including trailing bullet lines attached to a paragraph), bold (`**...**`),
 * italic (`*...*`), and inline code (`` `...` ``). Renders purely to React
 * elements — never uses `dangerouslySetInnerHTML`.
 */

const INLINE_TOKEN_RE = /(\*\*[^*\n]+\*\*|\*[^*\n]+\*|`[^`\n]+`)/g
const BULLET_LINE_RE = /^\s*[-*]\s+(.+)$/

function renderInline(text: string, keyPrefix: string): ReactNode[] {
  const parts = text.split(INLINE_TOKEN_RE)
  return parts.map((part, idx) => {
    const key = `${keyPrefix}-${idx}`
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return (
        <strong key={key} className="font-semibold text-on-surface">
          {part.slice(2, -2)}
        </strong>
      )
    }
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
      return (
        <em key={key} className="italic">
          {part.slice(1, -1)}
        </em>
      )
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code
          key={key}
          className="rounded bg-surface-low px-1 py-0.5 font-mono text-[0.9em] text-primary"
        >
          {part.slice(1, -1)}
        </code>
      )
    }
    return <Fragment key={key}>{part}</Fragment>
  })
}

type Block =
  | { kind: 'p'; text: string }
  | { kind: 'ul'; items: string[] }

function parseBlocks(content: string): Block[] {
  const normalized = content.replace(/\r\n/g, '\n')
  const rawBlocks = normalized.split(/\n{2,}/)
  const blocks: Block[] = []

  for (const raw of rawBlocks) {
    if (!raw.trim()) continue
    const lines = raw.split('\n')
    let paraLines: string[] = []
    let listItems: string[] = []

    const flushPara = () => {
      if (paraLines.length > 0) {
        blocks.push({ kind: 'p', text: paraLines.join('\n') })
        paraLines = []
      }
    }
    const flushList = () => {
      if (listItems.length > 0) {
        blocks.push({ kind: 'ul', items: listItems })
        listItems = []
      }
    }

    for (const line of lines) {
      const m = BULLET_LINE_RE.exec(line)
      if (m) {
        flushPara()
        listItems.push(m[1].trim())
      } else {
        flushList()
        paraLines.push(line)
      }
    }
    flushPara()
    flushList()
  }

  return blocks
}

interface MarkdownProseProps {
  content: string
  streaming?: boolean
  className?: string
}

export default function MarkdownProse({
  content,
  streaming = false,
  className = '',
}: MarkdownProseProps) {
  const blocks = parseBlocks(content)
  const cursor = streaming ? (
    <span className="inline-block w-2 h-4 ml-0.5 bg-primary animate-pulse align-middle" />
  ) : null

  if (blocks.length === 0) {
    return (
      <div className={className}>
        {cursor}
      </div>
    )
  }

  return (
    <div className={`space-y-3 break-words ${className}`}>
      {blocks.map((block, bIdx) => {
        const isLast = bIdx === blocks.length - 1
        if (block.kind === 'ul') {
          return (
            <ul key={`b-${bIdx}`} className="list-disc pl-5 space-y-1 text-on-surface">
              {block.items.map((item, iIdx) => {
                const isLastItem = isLast && iIdx === block.items.length - 1
                return (
                  <li key={`li-${iIdx}`} className="leading-relaxed">
                    {renderInline(item, `b-${bIdx}-li-${iIdx}`)}
                    {isLastItem && cursor}
                  </li>
                )
              })}
            </ul>
          )
        }
        return (
          <p key={`b-${bIdx}`} className="whitespace-pre-wrap">
            {renderInline(block.text, `b-${bIdx}`)}
            {isLast && cursor}
          </p>
        )
      })}
    </div>
  )
}
