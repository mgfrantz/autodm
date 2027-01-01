import { InlineIcon } from '../components/Icon'
import ThemeToggle from '../components/ThemeToggle'
import { useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import StarterHeroGrid from '../components/character/StarterHeroGrid'
import {
  createGame,
  createStarterCharacter,
  generateWorld,
  launchStarterAdventure,
  listAdventures,
  listCharacters,
  listStarterCharacters,
} from '../stores/api'
import type { AdventureSummary, Character, StarterCharacter } from '../types'

/**
 * World creation — pick a hero, then either open a ready-made adventure or
 * forge a world tailored to that hero.
 *
 * Both lists load independently and each section owns its loading, empty,
 * error and retry state, so a slow (or down) endpoint never blanks the page.
 * Starting anything requires a resolved hero; buttons stay disabled until one
 * is chosen.
 */

interface ToneOption {
  name: string
  tagline: string
  description: string
  art: string
}

/** Tone choices sent verbatim to the world generator, each with its own art. */
const TONES: ToneOption[] = [
  {
    name: 'Heroic Fantasy',
    tagline: 'Banners and bright deeds',
    description: 'A hopeful realm of noble quests, where courage can still turn the tide.',
    art: '/art/tone-heroic.svg',
  },
  {
    name: 'Dark Fantasy',
    tagline: 'Curses and hard choices',
    description: 'A grim world of old curses and harder choices, where every victory costs something.',
    art: '/art/tone-dark.svg',
  },
  {
    name: 'High Magic',
    tagline: 'Wild arcana everywhere',
    description: 'Floating citadels and wild arcana, where every ruin hums with sleeping power.',
    art: '/art/tone-magic.svg',
  },
  {
    name: 'Sword & Sorcery',
    tagline: 'Steel beyond the frontier',
    description: 'Pulp adventure at the edge of civilisation: treacherous sorcerers, ruined temples, keen steel.',
    art: '/art/tone-sword.svg',
  },
  {
    name: 'Gothic Horror',
    tagline: 'The night is listening',
    description: 'Candlelit manors and creeping dread, where the night always seems to be listening.',
    art: '/art/tone-gothic.svg',
  },
  {
    name: 'Mystery & Intrigue',
    tagline: 'Whispers in the court',
    description: 'Masked courts and whispered plots, where the truth is the deadliest treasure.',
    art: '/art/tone-intrigue.svg',
  },
]

type Mode = 'adventure' | 'generate'
type FetchStatus = 'loading' | 'loaded' | 'error'
type Working = { kind: 'generate' } | { kind: 'adventure'; id: string } | null

interface UiError {
  message: string
  hint?: string
}

interface WorldGenerationLocationState {
  characterId?: number
}

function SectionHeading({ numeral, id, children }: { numeral: string; id?: string; children: ReactNode }) {
  return (
    <h2 id={id} className="flex items-baseline gap-2 font-fantasy text-xl text-parchment-200">
      <span aria-hidden="true" className="text-sm text-gold-400">
        {numeral}
      </span>
      {children}
    </h2>
  )
}

function HeroSkeleton() {
  return (
    <div
      aria-hidden="true"
      className="rounded-lg border border-parchment-700/60 bg-parchment-900/50 p-3"
    >
      <div className="skeleton mb-2 h-3.5 w-2/3 rounded" />
      <div className="skeleton h-3 w-1/2 rounded" />
    </div>
  )
}

function AdventureSkeleton() {
  return (
    <div
      aria-hidden="true"
      className="rounded-lg border border-parchment-700/60 bg-parchment-900/50 p-4"
    >
      <div className="skeleton mb-2 h-4 w-1/2 rounded" />
      <div className="skeleton mb-2 h-3 w-5/6 rounded" />
      <div className="skeleton h-3 w-2/3 rounded" />
    </div>
  )
}

function InlineError({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div role="alert" className="rounded-lg border border-blood-700/70 bg-blood-900/30 p-4">
      <p className="text-parchment-200">{message}</p>
      <p className="mt-1 text-sm text-parchment-400">Check your connection and try again.</p>
      <button type="button" onClick={onRetry} className="btn-secondary mt-3 w-full py-1.5 text-sm sm:w-auto">
        Retry
      </button>
    </div>
  )
}

export default function WorldGeneration() {
  const navigate = useNavigate()
  const location = useLocation()
  const preselectedId =
    (location.state as WorldGenerationLocationState | null)?.characterId ?? null

  // --- Hero ---------------------------------------------------------------
  const [heroes, setHeroes] = useState<Character[]>([])
  const [heroStatus, setHeroStatus] = useState<FetchStatus>('loading')
  const [heroReload, setHeroReload] = useState(0)
  const [heroId, setHeroId] = useState<number | null>(preselectedId)
  const [starters, setStarters] = useState<StarterCharacter[]>([])
  const [showStarters, setShowStarters] = useState<boolean>(preselectedId === null)
  const [starterBusyId, setStarterBusyId] = useState<string | null>(null)
  const [starterError, setStarterError] = useState<string | null>(null)

  // --- Adventure / world form --------------------------------------------
  const [mode, setMode] = useState<Mode>('generate')
  const [tone, setTone] = useState(TONES[0].name)
  const [adventures, setAdventures] = useState<AdventureSummary[]>([])
  const [adventureStatus, setAdventureStatus] = useState<FetchStatus>('loading')
  const [adventureReload, setAdventureReload] = useState(0)

  // --- Shared transient state --------------------------------------------
  const [working, setWorking] = useState<Working>(null)
  const [error, setError] = useState<UiError | null>(null)
  const busy = working !== null

  useEffect(() => {
    let cancelled = false
    setHeroStatus('loading')
    listCharacters()
      .then((list) => {
        if (cancelled) return
        setHeroes(list)
        setHeroStatus('loaded')
      })
      .catch(() => {
        if (!cancelled) setHeroStatus('error')
      })
    return () => {
      cancelled = true
    }
  }, [heroReload])

  useEffect(() => {
    let cancelled = false
    setAdventureStatus('loading')
    listAdventures()
      .then((list) => {
        if (cancelled) return
        setAdventures(list)
        setAdventureStatus('loaded')
      })
      .catch(() => {
        if (!cancelled) setAdventureStatus('error')
      })
    return () => {
      cancelled = true
    }
  }, [adventureReload])

  useEffect(() => {
    let cancelled = false
    listStarterCharacters()
      .then((list) => {
        if (!cancelled && Array.isArray(list)) setStarters(list)
      })
      .catch(() => { /* starter roster is optional */ })
    return () => {
      cancelled = true
    }
  }, [])

  const selectedHero = useMemo(
    () => heroes.find((hero) => hero.id === heroId) ?? null,
    [heroes, heroId],
  )

  const availableStarters = useMemo(() => {
    if (heroes.length === 0) return starters
    const ownedKeys = new Set(
      heroes.map((h) => `${h.name.trim().toLowerCase()}::${h.char_class.trim().toLowerCase()}`),
    )
    const filtered = starters.filter(
      (s) => !ownedKeys.has(`${s.name.trim().toLowerCase()}::${s.char_class.trim().toLowerCase()}`),
    )
    return filtered
  }, [heroes, starters])

  /** A preselected id that isn't in the fetched list (deleted hero, stale link). */
  const missingPreselectedHero =
    heroStatus === 'loaded' && heroId !== null && selectedHero === null

  const selectedTone = TONES.find((option) => option.name === tone) ?? TONES[0]

  const chooseHero = (id: number) => {
    setHeroId(id)
    setError(null)
  }

  const handleRecruitStarter = async (starter: StarterCharacter) => {
    if (busy || starterBusyId) return
    setStarterBusyId(starter.id)
    setStarterError(null)
    setError(null)
    try {
      const created = await createStarterCharacter(starter.id)
      setHeroes((prev) => [created, ...prev])
      setHeroStatus('loaded')
      setHeroId(created.id)
    } catch {
      setStarterError(`Couldn't recruit ${starter.name}. Please try again.`)
    } finally {
      setStarterBusyId(null)
    }
  }

  const ensureHero = (): boolean => {
    if (selectedHero) return true
    setError({
      message: 'Choose a hero before you begin.',
      hint: 'Select one of your heroes above, or create a new one.',
    })
    return false
  }

  const handleGenerate = async () => {
    if (busy || !ensureHero() || !selectedHero) return
    setWorking({ kind: 'generate' })
    setError(null)
    try {
      const world = await generateWorld({ tone, character_id: selectedHero.id })
      const game = await createGame({
        name: 'New Adventure',
        character_id: selectedHero.id,
        world_id: world.id,
      })
      navigate(`/game/${game.game_id}`)
    } catch {
      setError({
        message: 'The world could not be forged.',
        hint: 'Check that the backend is running and the LLM is configured, then try again.',
      })
      setWorking(null)
    }
  }

  const handleStartAdventure = async (adventure: AdventureSummary) => {
    if (busy || !ensureHero() || !selectedHero) return
    setWorking({ kind: 'adventure', id: adventure.id })
    setError(null)
    try {
      const { world_id } = await launchStarterAdventure(adventure.id)
      const game = await createGame({
        name: adventure.name,
        character_id: selectedHero.id,
        world_id,
      })
      navigate(`/game/${game.game_id}`)
    } catch {
      setError({
        message: `Couldn't begin “${adventure.name}”.`,
        hint: 'Check that the backend is running, then try again.',
      })
      setWorking(null)
    }
  }

  return (
    <div className="view-enter mx-auto max-w-3xl p-4 sm:p-8">
      <header className="mb-6 sm:mb-8 border-b border-outline-variant pb-5">
        <div className="flex items-center justify-between gap-2 mb-3">
          <Link to="/" className="text-xs font-bold text-on-surface-variant hover:text-primary transition-colors">
            ← Back to Campaigns
          </Link>
          <ThemeToggle />
        </div>
        <p className="font-mono text-[11px] font-semibold uppercase tracking-[0.22em] text-primary">
          The Campaign Book
        </p>
        <h1 className="mt-1.5 font-headline text-3xl font-bold text-on-surface sm:text-4xl">
          Forge Your World
        </h1>
        <p className="mt-2 max-w-xl text-sm text-on-surface-variant sm:text-base">
          Choose a ready-made adventure, or let the Dungeon Master craft a realm around your
          hero.
        </p>
      </header>

      {/* ================= I. Hero ================= */}
      <section
        aria-labelledby="hero-heading"
        aria-busy={heroStatus === 'loading'}
        className="panel mb-6 animate-slide-up"
      >
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <SectionHeading numeral="I.">Choose Your Hero</SectionHeading>
          <Link
            to="/character/new"
            className="rounded text-sm font-semibold text-gold-400 underline-offset-4 transition-colors hover:text-gold-500 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-gold-400"
          >
            + New Hero
          </Link>
        </div>

        {heroStatus === 'loading' && (
          <>
            <span className="sr-only">Loading your heroes…</span>
            <div className="grid gap-3 sm:grid-cols-2">
              <HeroSkeleton />
              <HeroSkeleton />
            </div>
          </>
        )}

        {heroStatus === 'error' && (
          <InlineError
            message="Couldn't load your heroes."
            onRetry={() => setHeroReload((n) => n + 1)}
          />
        )}

        {heroStatus === 'loaded' && heroes.length === 0 && (
          <div className="rounded-lg border border-dashed border-parchment-700 bg-parchment-900/40 p-5 text-center">
            <p className="text-parchment-300">You have no heroes yet.</p>
            <p className="mt-1 text-sm text-parchment-500">
              Every campaign begins with one.
            </p>
            <Link to="/character/new" className="btn-primary mt-4 inline-flex">
              Create Your First Hero
            </Link>
          </div>
        )}

        {missingPreselectedHero && (
          <p role="status" className="mb-3 rounded-lg border border-gold-400/30 bg-parchment-900/60 p-3 text-sm text-parchment-300">
            That hero could not be found. Choose another below.
          </p>
        )}

        {heroStatus === 'loaded' && heroes.length > 0 && (
          <>
            {selectedHero ? (
              <div className="mb-3 flex items-center gap-3 rounded-lg border border-gold-400/40 bg-parchment-900/70 p-3">
                <div
                  aria-hidden="true"
                  className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full border border-gold-400/50 bg-gold-900 font-semibold text-lg text-primary"
                >
                  {selectedHero.name.charAt(0).toUpperCase()}
                </div>
                <div className="min-w-0 flex-1">
                  <p className="truncate font-semibold text-parchment-100">
                    {selectedHero.name}
                  </p>
                  <p className="truncate text-sm text-parchment-400">
                    Level {selectedHero.level} {selectedHero.race} {selectedHero.char_class}
                  </p>
                  <p className="text-xs text-parchment-500">
                    HP {selectedHero.current_hp}/{selectedHero.max_hp} · AC{' '}
                    {selectedHero.armor_class}
                  </p>
                </div>
                <span className="hidden shrink-0 rounded-full border border-gold-400/40 px-2 py-0.5 text-[10px] uppercase tracking-wider text-gold-400 sm:inline">
                  Selected
                </span>
              </div>
            ) : (
              <p className="mb-3 text-sm text-parchment-400">
                Select the hero who will carry this campaign.
              </p>
            )}

            <div
              role="group"
              aria-label="Your heroes"
              className="grid max-h-72 gap-2 overflow-y-auto pr-1 sm:grid-cols-2"
            >
              {heroes.map((hero) => {
                const selected = hero.id === heroId
                return (
                  <button
                    key={hero.id}
                    type="button"
                    aria-pressed={selected}
                    onClick={() => chooseHero(hero.id)}
                    disabled={busy}
                    className={`min-w-0 rounded-lg border p-3 text-left transition-all duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-gold-400 disabled:cursor-not-allowed disabled:opacity-60 ${
                      selected
                        ? 'border-gold-400/70 bg-parchment-800'
                        : 'border-parchment-700/60 bg-parchment-900/40 hover:border-parchment-600 hover:bg-parchment-800/70'
                    }`}
                  >
                    <span className="block truncate font-semibold text-parchment-200">
                      {hero.name}
                    </span>
                    <span className="block truncate text-xs text-parchment-400">
                      Lvl {hero.level} · {hero.race} {hero.char_class}
                    </span>
                  </button>
                )
              })}
            </div>
          </>
        )}

        {availableStarters.length > 0 && (
          <div className="mt-5 border-t border-outline-variant pt-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="font-headline text-lg font-bold text-on-surface">
                  Or recruit a starter hero
                </h3>
                {showStarters && (
                  <p className="text-xs text-on-surface-variant">
                    Pick a ready-made level 1 hero equipped with starting gear and spells.
                  </p>
                )}
              </div>
              <button
                type="button"
                aria-expanded={showStarters}
                onClick={() => setShowStarters((open) => !open)}
                className="btn-secondary px-3 py-1 text-xs"
              >
                {showStarters ? 'Hide starter heroes' : '+ Recruit a starter hero'}
              </button>
            </div>
            {starterError && (
              <p role="alert" className="mt-2 text-sm text-blood-400">
                {starterError}
              </p>
            )}
            {showStarters && (
              <div className="mt-3">
                <StarterHeroGrid
                  starters={availableStarters}
                  busyId={starterBusyId}
                  disabled={busy}
                  compact
                  primaryLabel="Recruit & Select"
                  onQuickStart={handleRecruitStarter}
                />
              </div>
            )}
          </div>
        )}
      </section>

      {/* ================= II. Adventure ================= */}
      <section
        aria-labelledby="adventure-heading"
        aria-busy={adventureStatus === 'loading' || working?.kind === 'adventure'}
        className="panel animate-slide-up"
        style={{ animationDelay: '0.1s' }}
      >
        <div className="mb-4">
          <SectionHeading numeral="II." id="adventure-heading">
            Choose Your Path
          </SectionHeading>
        </div>

        <div role="group" aria-label="Adventure source" className="mb-5 grid gap-2 sm:grid-cols-2">
          <button
            type="button"
            aria-pressed={mode === 'adventure'}
            onClick={() => {
              setMode('adventure')
              setError(null)
            }}
            disabled={busy}
            className={`rounded-lg border px-4 py-3 text-left transition-all duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-gold-400 disabled:cursor-not-allowed disabled:opacity-60 ${
              mode === 'adventure'
                ? 'border-gold-400/70 bg-parchment-800 text-parchment-100'
                : 'border-parchment-700/60 bg-parchment-900/40 text-parchment-300 hover:border-parchment-600 hover:bg-parchment-800/70'
            }`}
          >
            <span className="flex items-center justify-between gap-2">
              <span className="block font-fantasy text-sm">Ready-Made Adventures</span>
              <span className="rounded border border-primary/40 bg-surface-container px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-primary">
                Instant
              </span>
            </span>
            <span className="mt-0.5 block text-xs text-parchment-400">
              Hand-crafted tales, playable right away
            </span>
          </button>
          <button
            type="button"
            aria-pressed={mode === 'generate'}
            onClick={() => {
              setMode('generate')
              setError(null)
            }}
            disabled={busy}
            className={`rounded-lg border px-4 py-3 text-left transition-all duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-gold-400 disabled:cursor-not-allowed disabled:opacity-60 ${
              mode === 'generate'
                ? 'border-gold-400/70 bg-parchment-800 text-parchment-100'
                : 'border-parchment-700/60 bg-parchment-900/40 text-parchment-300 hover:border-parchment-600 hover:bg-parchment-800/70'
            }`}
          >
            <span className="block font-fantasy text-sm">Forge a New World</span>
            <span className="mt-0.5 block text-xs text-parchment-400">
              A unique realm shaped around your hero
            </span>
          </button>
        </div>

        {/* ---- Starter adventures ---- */}
        {mode === 'adventure' && (
          <div className="space-y-4">
            <p className="text-sm text-parchment-400">
              Ready-to-play, hand-crafted adventures. No LLM configuration is needed to begin.
            </p>

            {adventureStatus === 'loading' && (
              <>
                <span className="sr-only">Loading adventures…</span>
                <div className="space-y-3">
                  <AdventureSkeleton />
                  <AdventureSkeleton />
                </div>
              </>
            )}

            {adventureStatus === 'error' && (
              <InlineError
                message="Couldn't load the ready-made adventures."
                onRetry={() => setAdventureReload((n) => n + 1)}
              />
            )}

            {adventureStatus === 'loaded' && adventures.length === 0 && (
              <div className="rounded-lg border border-dashed border-parchment-700 bg-parchment-900/40 p-4 text-center text-sm text-parchment-400">
                No ready-made adventures are available. Forge a new world instead.
              </div>
            )}

            {adventureStatus === 'loaded' && adventures.length > 0 && (
              <ul className="space-y-3">
                {adventures.map((adventure) => {
                  const launching = working?.kind === 'adventure' && working.id === adventure.id
                  return (
                    <li key={adventure.id}>
                      <button
                        type="button"
                        onClick={() => handleStartAdventure(adventure)}
                        disabled={busy || !selectedHero}
                        aria-describedby={
                          !selectedHero && heroStatus === 'loaded' ? 'adventure-needs-hero' : undefined
                        }
                        className="w-full rounded-lg border border-parchment-700/60 bg-parchment-900/50 p-4 text-left transition-all duration-200 hover:-translate-y-0.5 hover:border-gold-400/50 hover:bg-parchment-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-gold-400 disabled:cursor-not-allowed disabled:opacity-60 disabled:hover:translate-y-0"
                      >
                        <div className="mb-1 flex flex-wrap items-start justify-between gap-2">
                          <h3 className="font-fantasy text-lg text-parchment-100">
                            {adventure.name}
                          </h3>
                          <span className="whitespace-nowrap rounded-full bg-parchment-800 px-2 py-0.5 text-xs text-parchment-400">
                            Level {adventure.recommended_level}+
                          </span>
                        </div>
                        <p className="text-sm text-parchment-300">{adventure.tagline}</p>
                        <p className="mt-1 text-xs leading-relaxed text-parchment-500">
                          {adventure.blurb}
                        </p>
                        <div className="mt-2 flex flex-wrap gap-1.5">
                          <span className="rounded bg-arcane-900/40 px-2 py-0.5 text-xs text-arcane-300">
                            {adventure.tone}
                          </span>
                          {adventure.tags.map((tag) => (
                            <span
                              key={tag}
                              className="rounded bg-parchment-800 px-2 py-0.5 text-xs text-parchment-500"
                            >
                              {tag}
                            </span>
                          ))}
                        </div>
                        <span className="mt-3 block text-right text-xs font-semibold text-gold-400">
                          {launching ? 'Opening the adventure…' : 'Begin this adventure →'}
                        </span>
                      </button>
                    </li>
                  )
                })}
              </ul>
            )}

            {!selectedHero && heroStatus === 'loaded' && (
              <p id="adventure-needs-hero" className="text-center text-sm text-parchment-500">
                Choose a hero above to begin an adventure.
              </p>
            )}
          </div>
        )}

        {/* ---- Generated world ---- */}
        {mode === 'generate' && (
          <div className="space-y-5">
            <div>
              <p className="mb-1 text-sm text-parchment-400">
                Set the mood. The Dungeon Master builds regions, factions and a campaign arc to
                match.
              </p>
              <p className="mb-3 text-xs text-parchment-500" aria-live="polite">
                Selected tone: <span className="text-gold-400">{selectedTone.name}</span> —{' '}
                {selectedTone.tagline}
              </p>
              <div className="grid gap-3 sm:grid-cols-2" role="group" aria-label="Campaign tone">
                {TONES.map((option) => {
                  const selected = option.name === tone
                  return (
                    <button
                      key={option.name}
                      type="button"
                      aria-pressed={selected}
                      onClick={() => setTone(option.name)}
                      disabled={busy}
                      className={`group overflow-hidden rounded-lg border text-left transition-all duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-gold-400 disabled:cursor-not-allowed disabled:opacity-60 ${
                        selected
                          ? 'border-gold-400/70 bg-parchment-800 shadow-lg shadow-black/30 ring-1 ring-gold-400/30'
                          : 'border-parchment-700/60 bg-parchment-900/40 hover:-translate-y-0.5 hover:border-parchment-600 hover:bg-parchment-800/70'
                      }`}
                    >
                      <img
                        src={option.art}
                        alt=""
                        loading="lazy"
                        className="h-16 w-full object-cover opacity-90 transition-opacity group-hover:opacity-100"
                      />
                      <span className="block p-3">
                        <span className="flex items-baseline justify-between gap-2">
                          <span className="font-fantasy text-sm text-parchment-100">
                            {option.name}
                          </span>
                          {selected && (
                            <span aria-hidden="true" className="shrink-0 text-xs text-gold-400">
                              ✦
                            </span>
                          )}
                        </span>
                        <span className="mt-1 block text-xs leading-relaxed text-parchment-400">
                          {option.description}
                        </span>
                      </span>
                    </button>
                  )
                })}
              </div>
            </div>

            <button
              type="button"
              className="btn-primary w-full py-3 text-base sm:text-lg"
              onClick={handleGenerate}
              disabled={busy || !selectedHero}
              aria-describedby={!selectedHero ? 'generate-needs-hero' : undefined}
            >
              {working?.kind === 'generate' ? (
                <span className="flex items-center justify-center gap-2">
                  <span aria-hidden="true" className="inline-block animate-spin">
                    <InlineIcon name="d20" />
                  </span>
                  The DM is weaving your world…
                </span>
              ) : (
                'Forge World & Begin Adventure'
              )}
            </button>

            {!selectedHero && heroStatus === 'loaded' && (
              <p id="generate-needs-hero" className="text-center text-sm text-parchment-500">
                Choose a hero above to forge a world for them.
              </p>
            )}

            {working?.kind === 'generate' && (
              <div
                role="status"
                aria-live="polite"
                className="animate-fade-in space-y-3 rounded-lg border border-arcane-700/50 bg-arcane-900/30 p-4"
              >
                <p className="text-sm text-parchment-300">
                  Mapping regions, factions and the first threads of your campaign…
                </p>
                <div className="space-y-2" aria-hidden="true">
                  <div className="skeleton h-3 w-3/4 rounded" />
                  <div className="skeleton h-3 w-full rounded" />
                  <div className="skeleton h-3 w-5/6 rounded" />
                </div>
              </div>
            )}
          </div>
        )}

        {/* ---- Shared error banner ---- */}
        {error && (
          <div
            role="alert"
            className="mt-4 animate-scale-in rounded-lg border border-blood-500/80 bg-blood-900/40 p-3 sm:p-4"
          >
            <p className="text-sm text-parchment-100">{error.message}</p>
            {error.hint && <p className="mt-1 text-xs text-parchment-400">{error.hint}</p>}
            <div className="mt-3 flex flex-wrap gap-2">
              {mode === 'generate' && !busy && (
                <button
                  type="button"
                  onClick={handleGenerate}
                  className="btn-primary px-4 py-1.5 text-sm"
                >
                  Try Again
                </button>
              )}
              <button
                type="button"
                onClick={() => setError(null)}
                className="btn-secondary px-4 py-1.5 text-sm"
              >
                Dismiss
              </button>
            </div>
          </div>
        )}
      </section>
    </div>
  )
}
