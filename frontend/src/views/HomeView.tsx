import { InlineIcon } from '../components/Icon'
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { listCharacters, listGames } from '../stores/api'
import type { Character } from '../types'

/**
 * Home — the campaign book cover.
 *
 * Continue Adventure comes first (a returning player's campaigns are the
 * fastest path back into the game), then a single New Adventure CTA that
 * starts at character creation, then existing heroes who can launch a new
 * world. Characters and games load *independently*: each section renders its
 * own loading, empty, error and retry state so one failing endpoint never
 * silently blanks the whole page.
 */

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
    <div role="alert" className="rounded-lg border border-blood-700/70 bg-blood-900/30 p-4">
      <p className="text-parchment-200">{message}</p>
      <p className="mt-1 text-sm text-parchment-400">Is the backend running?</p>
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

  const retryGames = () => setGamesReload((n) => n + 1)
  const retryCharacters = () => setCharactersReload((n) => n + 1)

  return (
    <div className="view-enter mx-auto max-w-4xl p-4 sm:p-8">
      {/* Illustrated banner — the campaign book cover. */}
      <header className="animate-scale-in relative mb-6 overflow-hidden rounded-xl border border-parchment-700/80 shadow-xl shadow-black/40 sm:mb-8">
        <img
          data-testid="banner-art"
          src={CAMPAIGN_ART}
          alt=""
          className="h-44 w-full object-cover sm:h-60"
        />
        {/* Dark wash keeps the title readable over any artwork. */}
        <div
          aria-hidden="true"
          className="absolute inset-0 bg-gradient-to-t from-parchment-900 via-parchment-900/55 to-transparent"
        />
        <div className="absolute inset-0 flex flex-col items-center justify-center px-4 py-6 text-center">
          <h1 className="font-fantasy text-4xl text-parchment-50 drop-shadow-lg sm:text-6xl">
            AutoDM
          </h1>
          <span
            aria-hidden="true"
            className="mt-2 h-px w-24 bg-gradient-to-r from-transparent via-gold-400 to-transparent"
          />
          <p className="mt-2 max-w-xl text-sm text-parchment-200 drop-shadow-md sm:text-base">
            A D&D adventure guided by your AI Dungeon Master
          </p>
        </div>
      </header>

      {/* Continue Adventure — first, so returning players jump straight back in. */}
      <section
        aria-labelledby="continue-adventure-heading"
        aria-busy={gamesState.status === 'loading'}
        className="panel mb-6 animate-slide-up"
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
          <div className="rounded-lg border border-dashed border-parchment-700 bg-parchment-900/40 p-4 text-center">
            <p className="text-parchment-300">No adventures in progress yet.</p>
            <p className="mt-1 text-sm text-parchment-500">
              Forge a hero below to begin your first quest.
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
                  className="panel-hover group block overflow-hidden rounded-lg border border-parchment-700/70 bg-parchment-900/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-gold-400"
                >
                  <img
                    data-testid="campaign-cover"
                    src={CAMPAIGN_ART}
                    alt=""
                    className="h-20 w-full object-cover opacity-90 transition-opacity group-hover:opacity-100"
                  />
                  <div className="p-3">
                    <h3 className="truncate font-semibold text-parchment-200">{game.name}</h3>
                    <p className="mt-0.5 truncate text-sm text-parchment-400">
                      {game.character_name} in {game.world_name}
                    </p>
                    {updated && (
                      <p className="mt-1 text-xs text-gold-400/90">Updated {updated}</p>
                    )}
                  </div>
                </Link>
              )
            })}
          </div>
        )}
      </section>

      {/* New Adventure — the single way into a fresh campaign: start with a hero. */}
      <section
        aria-labelledby="new-adventure-heading"
        className="panel mb-6 animate-slide-up"
        style={{ animationDelay: '0.1s' }}
      >
        <h2 id="new-adventure-heading" className="title-fantasy mb-3">
          New Adventure
        </h2>
        <Link
          to="/character/new"
          className="btn-primary inline-flex w-full items-center justify-center sm:w-auto"
        >
          <InlineIcon name="compass" /> Begin a New Adventure
        </Link>
        <p className="mt-3 text-sm text-parchment-400">
          Create your hero, and AutoDM will generate a world shaped around them.
        </p>
      </section>

      {/* Existing heroes — each can launch a fresh world. */}
      <section
        aria-labelledby="your-heroes-heading"
        aria-busy={charactersState.status === 'loading'}
        className="panel mb-6 animate-slide-up"
        style={{ animationDelay: '0.15s' }}
      >
        <h2 id="your-heroes-heading" className="title-fantasy mb-4">
          Your Heroes
        </h2>

        {charactersState.status === 'loading' && (
          <>
            <span className="sr-only">Loading your heroes…</span>
            <div className="grid gap-3 sm:grid-cols-2">
              <SkeletonCard />
              <SkeletonCard />
            </div>
          </>
        )}

        {charactersState.status === 'error' && (
          <SectionError message="Couldn't load your heroes." onRetry={retryCharacters} />
        )}

        {charactersState.status === 'loaded' && charactersState.items.length === 0 && (
          <div className="rounded-lg border border-dashed border-parchment-700 bg-parchment-900/40 p-4 text-center">
            <p className="text-parchment-300">No heroes yet.</p>
            <p className="mt-1 text-sm text-parchment-500">
              Create one above to start adventuring.
            </p>
          </div>
        )}

        {charactersState.status === 'loaded' && charactersState.items.length > 0 && (
          <div className="grid gap-3 sm:grid-cols-2">
            {charactersState.items.map((character) => (
              <div
                key={character.id}
                data-testid="hero-card"
                className="flex flex-col gap-2 rounded-lg border border-parchment-700/70 bg-parchment-900/50 p-3"
              >
                <div className="min-w-0">
                  <h3 className="truncate font-semibold text-parchment-200">{character.name}</h3>
                  <p className="truncate text-sm text-parchment-400">
                    Level {character.level} {character.race} {character.char_class}
                  </p>
                </div>
                <p className="text-sm text-parchment-400">
                  HP {character.current_hp}/{character.max_hp}
                  <span aria-hidden="true" className="mx-1.5">
                    ·
                  </span>
                  AC {character.armor_class}
                </p>
                <button
                  type="button"
                  onClick={() => navigate('/world/new', { state: { characterId: character.id } })}
                  className="btn-secondary mt-auto w-full py-1.5 text-sm sm:w-auto"
                >
                  <InlineIcon name="map" /> Launch New World
                </button>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}
