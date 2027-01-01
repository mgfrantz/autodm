import Icon, { InlineIcon } from '../components/Icon'
import ThemeToggle from '../components/ThemeToggle'
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import StarterHeroGrid from '../components/character/StarterHeroGrid'
import { createStarterCharacter, listCharacters, listGames, listStarterCharacters } from '../stores/api'
import type { Character, StarterCharacter } from '../types'

/** A saved campaign, as returned by GET /api/game/ (see backend `list_games`). */
interface GameSummary {
  id: number
  name: string
  character_name: string
  world_name: string
  updated_at: string | null
}

/** Independent per-section fetch state. */
interface SectionState<T> {
  status: 'loading' | 'loaded' | 'error'
  items: T[]
}

const INITIAL_GAMES: SectionState<GameSummary> = { status: 'loading', items: [] }
const INITIAL_CHARACTERS: SectionState<Character> = { status: 'loading', items: [] }

/** Illustrated campaign artwork (added by the art phase). */
const CAMPAIGN_ART = '/art/campaign.svg'

/** "Dec 21, 2026"-style date, or null when missing/unparseable. */
function formatUpdatedAt(iso: string | null): string | null {
  if (!iso) return null
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return null
  return date.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' })
}

function SkeletonCard() {
  return (
    <div className="rounded-lg border border-parchment-700/60 bg-parchment-900/50 p-3" aria-hidden="true">
      <div className="skeleton mb-2 h-3.5 w-3/4 rounded" />
      <div className="skeleton h-3 w-1/2 rounded" />
    </div>
  )
}

function SectionError({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div role="alert" className="border-t border-border py-4 text-sm">
      <p className="text-parchment-200">{message}</p>
      <p className="mt-1 text-sm text-parchment-400">Check your connection and try again.</p>
      <button
        type="button"
        onClick={onRetry}
        className="btn-secondary mt-3 w-full py-1.5 text-sm sm:w-auto"
      >
        Retry
      </button>
    </div>
  )
}

export default function HomeView() {
  const navigate = useNavigate()

  const [gamesState, setGamesState] = useState<SectionState<GameSummary>>(INITIAL_GAMES)
  const [charactersState, setCharactersState] = useState<SectionState<Character>>(INITIAL_CHARACTERS)
  const [starters, setStarters] = useState<StarterCharacter[]>([])
  const [starterBusyId, setStarterBusyId] = useState<string | null>(null)
  const [starterError, setStarterError] = useState<string | null>(null)

  // Bumped by each section's Retry button to refetch just that section.
  const [gamesReload, setGamesReload] = useState(0)
  const [charactersReload, setCharactersReload] = useState(0)

  useEffect(() => {
    let cancelled = false
    setGamesState({ status: 'loading', items: [] })
    listGames()
      .then((games) => {
        if (!cancelled) setGamesState({ status: 'loaded', items: games as GameSummary[] })
      })
      .catch(() => {
        if (!cancelled) setGamesState({ status: 'error', items: [] })
      })
    return () => {
      cancelled = true
    }
  }, [gamesReload])

  useEffect(() => {
    let cancelled = false
    setCharactersState({ status: 'loading', items: [] })
    listCharacters()
      .then((characters) => {
        if (!cancelled) setCharactersState({ status: 'loaded', items: characters })
      })
      .catch(() => {
        if (!cancelled) setCharactersState({ status: 'error', items: [] })
      })
    return () => {
      cancelled = true
    }
  }, [charactersReload])

  useEffect(() => {
    let cancelled = false
    listStarterCharacters()
      .then((list) => {
        if (!cancelled && Array.isArray(list)) setStarters(list)
      })
      .catch(() => { /* starter roster is optional on Home */ })
    return () => {
      cancelled = true
    }
  }, [])

  const retryGames = () => setGamesReload((n) => n + 1)
  const retryCharacters = () => setCharactersReload((n) => n + 1)

  const handleQuickStartStarter = async (starter: StarterCharacter) => {
    if (starterBusyId) return
    setStarterBusyId(starter.id)
    setStarterError(null)
    try {
      const character = await createStarterCharacter(starter.id)
      navigate('/world/new', { state: { characterId: character.id } })
    } catch {
      setStarterError(`Couldn't prepare ${starter.name}. Please try again.`)
      setStarterBusyId(null)
    }
  }

  return (
    <main className="view-enter mx-auto max-w-6xl px-4 py-5 sm:px-8 sm:py-8">
      <div className="mb-4 flex items-center justify-between gap-2 border-b border-outline-variant pb-3">
        <div className="flex items-center gap-2">
          <Icon name="d20" size={20} className="text-primary" />
          <span className="font-headline text-xl font-bold text-on-surface">Slate Chronicle</span>
          <span className="text-outline-variant" aria-hidden="true">/</span>
          <span className="font-mono text-xs font-medium text-on-surface-variant">Campaign Folio</span>
        </div>
        <ThemeToggle />
      </div>

      <header className="relative isolate overflow-hidden rounded border border-outline-variant bg-[#004549]">
        <img
          data-testid="banner-art"
          src={CAMPAIGN_ART}
          alt=""
          className="absolute inset-0 -z-20 h-full w-full object-cover object-[70%_center] opacity-80"
        />
        <div aria-hidden="true" className="absolute inset-0 -z-10 bg-gradient-to-r from-[#091c1e]/95 via-[#091c1e]/70 to-[#091c1e]/20" />
        <div className="px-6 py-10 sm:px-12 sm:py-16 text-white">
          <h1 className="flex items-center gap-3 font-headline text-4xl font-bold tracking-tight sm:text-6xl text-white">
            <Icon name="d20" className="size-10 text-[#92D5DA] sm:size-12" /> AutoDM
          </h1>
          <p className="mb-7 mt-3 max-w-md text-sm text-[#E1E9EA] sm:text-base">
            A D&amp;D adventure guided by your AI Dungeon Master
          </p>
          <Link
            to="/character/new"
            className="inline-flex min-h-10 items-center justify-center gap-2 rounded border border-transparent bg-[#F8FAF9] px-5 py-2.5 text-sm font-bold text-[#004549] transition-colors duration-state-change hover:bg-[#DBE4E5]"
          >
            <InlineIcon name="plus" /> Begin a New Adventure
          </Link>
        </div>
      </header>

      <div className="mt-9 grid gap-9 lg:grid-cols-[1.8fr_1fr] lg:gap-12">
        {/* Continue Adventure — first, so returning players jump straight back in. */}
        <section
          aria-labelledby="continue-adventure-heading"
          aria-busy={gamesState.status === 'loading'}
          className="min-w-0"
        >
          <h2 id="continue-adventure-heading" className="title-fantasy mb-4">
            Continue Adventure
          </h2>

          {gamesState.status === 'loading' && (
            <>
              <span className="sr-only">Loading your adventures…</span>
              <div className="grid gap-3 sm:grid-cols-2">
                <SkeletonCard />
                <SkeletonCard />
              </div>
            </>
          )}

          {gamesState.status === 'error' && (
            <SectionError message="Couldn't load your adventures." onRetry={retryGames} />
          )}

          {gamesState.status === 'loaded' && gamesState.items.length === 0 && (
            <div className="border-t border-border py-5 text-sm">
              <p className="text-parchment-300">No adventures in progress yet.</p>
              <p className="mt-1 text-sm text-parchment-500">
                Start a new adventure to create your first campaign.
              </p>
            </div>
          )}

          {gamesState.status === 'loaded' && gamesState.items.length > 0 && (
            <div className="grid gap-3 sm:grid-cols-2">
              {gamesState.items.map((game) => {
                const updated = formatUpdatedAt(game.updated_at)
                return (
                  <Link
                    key={game.id}
                    to={`/game/${game.id}`}
                    className="panel-hover group block overflow-hidden rounded-lg border border-parchment-700/70 bg-card focus:outline-none focus-visible:ring-2 focus-visible:ring-gold-400"
                  >
                    <img
                      data-testid="campaign-cover"
                      src={CAMPAIGN_ART}
                      alt=""
                      className="h-24 w-full object-cover grayscale transition-[filter] group-hover:grayscale-0"
                    />
                    <div className="p-3.5">
                      <h3 className="truncate font-headline text-xl font-bold text-on-surface">{game.name}</h3>
                      <p className="mt-0.5 truncate text-sm text-on-surface-variant">
                        {game.character_name} in {game.world_name}
                      </p>
                      {updated && (
                        <p className="mt-1.5 font-mono text-xs text-primary tabular-nums">Updated {updated}</p>
                      )}
                    </div>
                  </Link>
                )
              })}
            </div>
          )}
        </section>

        {/* Existing heroes — each can launch a fresh world. */}
        <section
          aria-labelledby="your-heroes-heading"
          aria-busy={charactersState.status === 'loading'}
          className="min-w-0"
        >
          <h2 id="your-heroes-heading" className="title-fantasy mb-4">
            Your Heroes
          </h2>

          {charactersState.status === 'loading' && (
            <>
              <span className="sr-only">Loading your heroes…</span>
              <div className="divide-y divide-border border-t border-border">
                <SkeletonCard />
                <SkeletonCard />
              </div>
            </>
          )}

          {charactersState.status === 'error' && (
            <SectionError message="Couldn't load your heroes." onRetry={retryCharacters} />
          )}

          {charactersState.status === 'loaded' && charactersState.items.length === 0 && (
            <div className="border-t border-border py-5 text-sm">
              <p className="text-parchment-300">No heroes yet.</p>
              <p className="mt-1 text-sm text-parchment-500">
                Heroes you create will appear here.
              </p>
            </div>
          )}

          {charactersState.status === 'loaded' && charactersState.items.length > 0 && (
            <div className="divide-y divide-border border-t border-border">
              {charactersState.items.map((character) => (
                <div
                  key={character.id}
                  data-testid="hero-card"
                  className="flex flex-col gap-1 py-4"
                >
                  <div className="min-w-0">
                    <h3 className="truncate font-headline text-xl font-bold text-on-surface">{character.name}</h3>
                    <p className="truncate text-sm text-on-surface-variant">
                      Level {character.level} {character.race} {character.char_class}
                    </p>
                  </div>
                  <p className="font-mono text-xs text-on-surface-variant tabular-nums">
                    HP {character.current_hp}/{character.max_hp}
                    <span aria-hidden="true" className="mx-1.5">
                      ·
                    </span>
                    AC {character.armor_class}
                  </p>
                  <button
                    type="button"
                    onClick={() => navigate('/world/new', { state: { characterId: character.id } })}
                    className="mt-2 flex min-h-9 items-center gap-2 self-start text-sm font-medium text-primary hover:underline"
                  >
                    <InlineIcon name="map" /> Launch New World
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {starters.length > 0 && (
        <section
          aria-labelledby="starter-heroes-heading"
          className="mt-10 border-t border-outline-variant pt-7"
        >
          <div className="mb-4">
            <h2 id="starter-heroes-heading" className="title-fantasy">
              Starter Heroes
            </h2>
            <p className="mt-1 text-sm text-on-surface-variant">
              Pick a pre-built level 1 hero equipped with starting gear and spells to launch straight into a world.
            </p>
          </div>
          {starterError && (
            <p role="alert" className="mb-3 text-sm text-blood-400">
              {starterError}
            </p>
          )}
          <StarterHeroGrid
            starters={starters}
            busyId={starterBusyId}
            primaryLabel="Play"
            onQuickStart={handleQuickStartStarter}
          />
        </section>
      )}
    </main>
  )
}
