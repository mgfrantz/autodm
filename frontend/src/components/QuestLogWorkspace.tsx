import { useState } from 'react'
import type { StoryEntry } from '../types'
import Icon from './Icon'
import QuestLogPanel from './QuestLogPanel'

interface QuestLogWorkspaceProps {
  gameId: number
  currentAct: number
  location: string
  visitedLocations: string[]
  conditions: string[]
  onNarration: (entry: StoryEntry) => void
  onAskRecap: () => void
}

interface SessionNote {
  id: string
  text: string
}

function readNotes(gameId: number): SessionNote[] {
  try {
    const raw = localStorage.getItem(`autodm-notes-${gameId}`)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

function saveNotes(gameId: number, notes: SessionNote[]) {
  try {
    localStorage.setItem(`autodm-notes-${gameId}`, JSON.stringify(notes))
  } catch {
    /* ignore storage limits */
  }
}

export default function QuestLogWorkspace({
  gameId,
  currentAct,
  location,
  visitedLocations,
  conditions,
  onNarration,
  onAskRecap,
}: QuestLogWorkspaceProps) {
  const [notes, setNotes] = useState<SessionNote[]>(() => readNotes(gameId))
  const [draft, setDraft] = useState('')

  const addNote = () => {
    const text = draft.trim()
    if (!text) return
    const next = [{ id: `${Date.now()}`, text }, ...notes]
    setNotes(next)
    saveNotes(gameId, next)
    setDraft('')
  }

  const removeNote = (id: string) => {
    const next = notes.filter((n) => n.id !== id)
    setNotes(next)
    saveNotes(gameId, next)
  }

  return (
    <div className="flex flex-col gap-5 view-enter">
      {/* Header */}
      <div className="border-b border-outline-variant pb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-headline text-3xl sm:text-4xl font-bold text-on-surface">
            Campaign Quest Log
          </h1>
          <p className="text-sm text-on-surface-variant">
            Act {currentAct} · Tracked automatically by the Dungeon Master
          </p>
        </div>

        <button
          type="button"
          onClick={onAskRecap}
          className="inline-flex items-center gap-1.5 rounded border border-primary bg-surface-variant px-3.5 py-2 text-xs font-bold text-primary hover:bg-primary hover:text-on-primary transition-colors duration-state-change"
        >
          <Icon name="sparkles" size={14} />
          Ask DM for Lore Recap
        </button>
      </div>

      {/* Two-column ledger */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <section aria-label="Quests" className="lg:col-span-8">
          <div className="panel p-4 sm:p-5">
            <QuestLogPanel gameId={gameId} onNarration={onNarration} />
          </div>
        </section>

        <aside aria-label="World Memory and Notes" className="lg:col-span-4 flex flex-col gap-4">
          {/* World Memory */}
          <div className="panel p-4 flex flex-col gap-3">
            <h2 className="font-title text-sm font-bold text-on-surface border-b border-outline-variant pb-2">
              World &amp; Location
            </h2>
            <div className="rounded border border-outline-variant bg-surface-low p-3">
              <span className="text-[11px] font-bold uppercase tracking-wide text-on-surface-variant">
                Current Location
              </span>
              <p className="mt-0.5 flex items-center gap-1.5 text-sm font-bold text-on-surface">
                <Icon name="map" size={15} className="text-primary shrink-0" />
                {location || 'Unknown'}
              </p>
            </div>

            {visitedLocations.length > 0 && (
              <div>
                <h3 className="text-[11px] font-bold uppercase tracking-wide text-on-surface-variant mb-1.5">
                  Visited Places
                </h3>
                <div className="flex flex-wrap gap-1.5">
                  {visitedLocations.map((loc) => (
                    <span
                      key={loc}
                      className="rounded-full border border-outline-variant bg-surface-low px-2.5 py-0.5 text-xs text-on-surface-variant"
                    >
                      {loc}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {conditions.length > 0 && (
              <div>
                <h3 className="text-[11px] font-bold uppercase tracking-wide text-secondary mb-1.5">
                  Active Conditions
                </h3>
                <div className="flex flex-wrap gap-1.5">
                  {conditions.map((cond) => (
                    <span
                      key={cond}
                      className="rounded border border-secondary/40 bg-secondary-container/20 px-2 py-0.5 text-xs font-semibold text-secondary"
                    >
                      {cond}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Session Notes */}
          <div className="panel p-4 flex flex-col gap-3">
            <h2 className="font-title text-sm font-bold text-on-surface border-b border-outline-variant pb-2">
              Session Notes
            </h2>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                addNote()
              }}
              className="flex gap-2"
            >
              <input
                type="text"
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                placeholder="Jot a campaign note..."
                className="input-field flex-1"
                aria-label="New campaign note"
              />
              <button type="submit" className="btn-primary text-xs px-3 py-1.5" disabled={!draft.trim()}>
                Save
              </button>
            </form>
            {notes.length === 0 ? (
              <p className="text-xs text-on-surface-variant">
                Notes you save here stay in this browser for this campaign.
              </p>
            ) : (
              <ul className="space-y-1.5">
                {notes.map((n) => (
                  <li
                    key={n.id}
                    className="flex items-start justify-between gap-2 rounded border border-outline-variant bg-surface-low px-2.5 py-2 text-xs text-on-surface"
                  >
                    <span className="break-words">{n.text}</span>
                    <button
                      type="button"
                      aria-label="Delete note"
                      onClick={() => removeNote(n.id)}
                      className="text-on-surface-variant hover:text-secondary shrink-0 leading-none"
                    >
                      ×
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </aside>
      </div>
    </div>
  )
}
