/**
 * Reusable grid of pre-bundled starter hero cards styled in Slate Chronicle.
 *
 * Used across HomeView (quick play), CharacterCreation (quick play or load into
 * the wizard to customize), and WorldGeneration (recruit & select inline).
 * Button labels always include the hero's full name so assistive tech and tests
 * never collide with single-word race/class buttons elsewhere on the page.
 */
import PortraitGlyph from './PortraitArt'
import type { StarterCharacter } from '../../types'

interface StarterHeroGridProps {
  starters: StarterCharacter[]
  /** ID of the starter currently being created, if any. */
  busyId: string | null
  disabled?: boolean
  /** Tighter 2-column layout used inside WorldGeneration Section I. */
  compact?: boolean
  /** Visible verb for the primary quick-start button (e.g. "Play", "Recruit & Select"). */
  primaryLabel?: string
  onQuickStart: (starter: StarterCharacter) => void
  onCustomize?: (starter: StarterCharacter) => void
}

export default function StarterHeroGrid({
  starters,
  busyId,
  disabled = false,
  compact = false,
  primaryLabel = 'Play',
  onQuickStart,
  onCustomize,
}: StarterHeroGridProps) {
  const anyBusy = disabled || busyId !== null

  return (
    <div
      className={
        compact
          ? 'grid grid-cols-1 gap-2.5 sm:grid-cols-2'
          : 'grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3'
      }
    >
      {starters.map((starter) => {
        const isCreating = busyId === starter.id
        return (
          <article
            key={starter.id}
            data-testid={`starter-hero-${starter.id}`}
            className={`flex flex-col rounded border border-outline-variant bg-surface-container-low transition-colors duration-state-change hover:border-primary/60 ${
              compact ? 'p-3' : 'p-3.5'
            }`}
          >
            <div className="flex items-start gap-3">
              <PortraitGlyph
                id={starter.portrait_id}
                className={`${compact ? 'h-10 w-10' : 'h-11 w-11'} shrink-0 rounded bg-[#171B1B]`}
              />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-0.5">
                  <h3 className="truncate font-headline text-lg font-bold leading-snug text-on-surface">
                    {starter.name}
                  </h3>
                  <span className="shrink-0 rounded border border-outline-variant bg-surface-container px-1.5 py-0.5 font-mono text-[10px] font-medium uppercase tracking-wider text-on-surface-variant">
                    {starter.role}
                  </span>
                </div>
                <p className="truncate text-xs text-on-surface-variant">
                  {starter.race} {starter.char_class} · {starter.background}
                </p>
              </div>
            </div>

            {!compact && (
              <p className="mt-2.5 line-clamp-2 text-xs leading-relaxed text-on-surface-variant">
                {starter.tagline}
              </p>
            )}

            <p className="mt-2.5 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 font-mono text-[11px] text-primary tabular-nums">
              <span>HP {starter.max_hp}</span>
              <span aria-hidden="true" className="text-outline-variant">·</span>
              <span>AC {starter.armor_class}</span>
              <span aria-hidden="true" className="text-outline-variant">·</span>
              <span className="truncate text-on-surface-variant">{starter.starting_weapon}</span>
              {starter.spell_count > 0 && (
                <>
                  <span aria-hidden="true" className="text-outline-variant">·</span>
                  <span>{starter.spell_count} spells</span>
                </>
              )}
            </p>

            <div className="mt-auto flex flex-wrap items-center gap-2 pt-3">
              <button
                type="button"
                aria-label={`${primaryLabel} ${starter.name}`}
                disabled={anyBusy}
                onClick={() => onQuickStart(starter)}
                className="btn-primary flex-1 px-3 py-1.5 text-xs"
              >
                {isCreating ? 'Preparing…' : primaryLabel}
              </button>
              {onCustomize && (
                <button
                  type="button"
                  aria-label={`Customize ${starter.name}`}
                  disabled={anyBusy}
                  onClick={() => onCustomize(starter)}
                  className="btn-secondary px-3 py-1.5 text-xs"
                >
                  Customize
                </button>
              )}
            </div>
          </article>
        )
      })}
    </div>
  )
}
