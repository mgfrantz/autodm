import { useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { InlineIcon } from './Icon'

/** Follow the stream inside the log until the reader scrolls back. */
export default function MessageScroller({ children, compact }: { children: ReactNode; compact: boolean }) {
  const viewport = useRef<HTMLDivElement>(null)
  const content = useRef<HTMLDivElement>(null)
  const [following, setFollowing] = useState(true)

  useLayoutEffect(() => {
    const log = viewport.current
    if (!following || !log || !content.current) return
    const jump = () => { log.scrollTop = log.scrollHeight }
    jump()
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(jump)
    observer.observe(content.current)
    observer.observe(log)
    return () => observer.disconnect()
  }, [following])

  return (
    <div className={`relative flex flex-1 flex-col min-h-0 ${compact ? 'min-h-[34vh] max-h-[52dvh]' : 'min-h-48 max-h-[58dvh] lg:max-h-none'}`}>
      <div
        ref={viewport}
        className="flex-1 overflow-y-auto rounded"
        role="log"
        aria-live="polite"
        aria-label="Adventure log"
        tabIndex={0}
        onScroll={({ currentTarget: log }) => {
          setFollowing(log.scrollHeight - log.scrollTop - log.clientHeight < 24)
        }}
      >
        <div ref={content} className="mx-auto max-w-3xl space-y-4 px-1 py-3 sm:px-2">
          {children}
        </div>
      </div>
      {!following && (
        <button
          type="button"
          className="btn-secondary absolute bottom-2 left-1/2 -translate-x-1/2 whitespace-nowrap shadow-sm"
          onClick={() => { setFollowing(true); viewport.current?.focus({ preventScroll: true }) }}
        >
          <InlineIcon name="chevron-down" /> Latest turn
        </button>
      )}
    </div>
  )
}
