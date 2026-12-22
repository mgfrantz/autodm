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
    <div className={`relative mb-4 flex flex-1 flex-col ${compact ? "min-h-[40vh] max-h-[60vh]" : "min-h-40"}`}>
      <div
        ref={viewport}
        className="flex-1 overflow-y-auto rounded-lg"
        role="log"
        aria-live="polite"
        aria-label="Adventure log"
        tabIndex={0}
        onScroll={({ currentTarget: log }) => {
          setFollowing(log.scrollHeight - log.scrollTop - log.clientHeight < 24)
        }}
      >
        <div ref={content} className="mx-auto max-w-[72ch] space-y-6 px-2 py-5 sm:px-5">
          {children}
        </div>
      </div>
      {!following && (
        <button type="button" className="btn-secondary absolute bottom-2 left-1/2 -translate-x-1/2 whitespace-nowrap shadow-lg"
          onClick={() => { setFollowing(true); viewport.current?.focus({ preventScroll: true }) }}>
          <InlineIcon name="chevron-down" /> Latest turn
        </button>
      )}
    </div>
  )
}
