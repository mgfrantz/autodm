import { useMemo } from 'react'
import type { GameEvent } from '../types'
import {
  eventAccent,
  eventIcon,
  summarizeEvent,
} from '../utils/gameEvents'
import DiceRollCard from './DiceRollCard'
import CheckPromptCard from './CheckPromptCard'
import AttackCard from './AttackCard'
import DamageCard from './DamageCard'
import InitiativeCard from './InitiativeCard'
import SpellCastCard from './SpellCastCard'
import LootCard from './LootCard'
import ConditionCard from './ConditionCard'
import ConcentrationCard from './ConcentrationCard'

/* ------------------------------------------------------------------ *
 * GameEventRenderer — dispatches a GameEvent to the correct component.
 *
 * - dice_roll → <DiceRollCard />
 * - check_prompt → <CheckPromptCard />
 * - attack → <AttackCard />
 * - damage → <DamageCard />
 * - initiative → <InitiativeCard />
 * - spell_cast → <SpellCastCard />
 * - loot → <LootCard />
 * - condition_applied → <ConditionCard />
 * - concentration → <ConcentrationCard />
 * - unknown types → null (forward-compatible with future phases)
 *
 * UI polish:
 * - `animate` forwards to dice/attack cards to enable the dice-tumble flourish.
 * - `collapsed` renders a compact one-line summary (click to re-expand) instead
 *   of the full card, so old events don't crowd the log.
 * ------------------------------------------------------------------ */

interface GameEventRendererProps {
  event: GameEvent
  gameId: number
  onDismiss?: () => void
  /** Enable the dice-tumble animation on dice/attack cards (opt-in). */
  animate?: boolean
  /** When true, render a compact one-line summary instead of the full card. */
  collapsed?: boolean
  /** Called when the user clicks a collapsed event to expand it (or vice-versa). */
  onToggleCollapse?: () => void
  /** Forwarded to CheckPromptCard when a player check finishes resolving. */
  onCheckResolved?: (result: GameEvent) => void
  /** Forwarded to CheckPromptCard for 1-tap follow-up submission to the DM. */
  onContinueWithCheck?: (message: string) => void
}

export default function GameEventRenderer({
  event,
  gameId,
  onDismiss,
  animate = false,
  collapsed = false,
  onToggleCollapse,
  onCheckResolved,
  onContinueWithCheck,
}: GameEventRendererProps) {
  // Collapsed view — compact, accent-coloured one-line summary inside a dark
  // readout inset so all damage/school/rarity hues stay high-contrast in both themes.
  if (collapsed) {
    return (
      <div className="dice-inset rounded border p-0.5 mt-2">
        <CollapsedEventLine event={event} onDismiss={onDismiss} onToggleCollapse={onToggleCollapse} />
      </div>
    )
  }

  let card: JSX.Element | null = null
  switch (event.type) {
    case 'dice_roll':
      card = <DiceRollCard event={event} onDismiss={onDismiss} animate={animate} />
      break
    case 'check_prompt':
      card = (
        <CheckPromptCard
          event={event}
          gameId={gameId}
          onDismiss={onDismiss}
          onResolved={onCheckResolved}
          onContinueWithResult={onContinueWithCheck}
        />
      )
      break
    case 'attack':
      card = <AttackCard event={event} onDismiss={onDismiss} animate={animate} />
      break
    case 'damage':
      card = <DamageCard event={event} onDismiss={onDismiss} />
      break
    case 'initiative':
      card = <InitiativeCard event={event} onDismiss={onDismiss} />
      break
    case 'spell_cast':
      card = <SpellCastCard event={event} onDismiss={onDismiss} />
      break
    case 'loot':
      card = <LootCard event={event} onDismiss={onDismiss} />
      break
    case 'condition_applied':
      card = <ConditionCard event={event} onDismiss={onDismiss} />
      break
    case 'concentration':
      card = <ConcentrationCard event={event} onDismiss={onDismiss} />
      break
    default:
      return null
  }
  return <div className="dice-inset rounded border px-2 pb-2 pt-0.5 mt-2">{card}</div>
}

/* ------------------------------------------------------------------ *
 * CollapsedEventLine — the compact one-line summary shown when an event
 * is collapsed. Click anywhere on the line (or the chevron) to expand.
 * ------------------------------------------------------------------ */

interface CollapsedEventLineProps {
  event: GameEvent
  onDismiss?: () => void
  onToggleCollapse?: () => void
}

function CollapsedEventLine({ event, onDismiss, onToggleCollapse }: CollapsedEventLineProps) {
  const accent = useMemo(() => eventAccent(event), [event])
  const icon = useMemo(() => eventIcon(event), [event])
  const summary = useMemo(() => summarizeEvent(event), [event])

  return (
    <div
      className={`rounded-lg border ${accent.border} ${accent.bg} px-3 py-1.5 mt-2 flex items-center gap-2 text-xs animate-scale-in`}
      role="status"
      aria-label={summary}
    >
      <button
        type="button"
        onClick={onToggleCollapse}
        className="flex items-center gap-1.5 min-w-0 flex-1 text-left hover:opacity-90 transition-opacity"
        aria-label={`Expand event: ${summary}`}
        title="Expand"
      >
        <span aria-hidden className="shrink-0">{icon}</span>
        <span className={`truncate font-medium ${accent.text}`}>{summary}</span>
        <span aria-hidden className="shrink-0 text-parchment-500">▾</span>
      </button>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          className="text-parchment-500 hover:text-parchment-200 px-1 rounded transition-colors shrink-0"
          aria-label="Dismiss event"
          title="Dismiss"
        >
          ✕
        </button>
      )}
    </div>
  )
}
