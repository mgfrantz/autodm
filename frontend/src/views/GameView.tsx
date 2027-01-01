import MessageScroller from '../components/MessageScroller'
import Icon, { InlineIcon, type IconName } from '../components/Icon'
import { useState, useEffect, useRef, useCallback, lazy, Suspense, type ReactNode } from 'react'
import { useParams, Link } from 'react-router-dom'
import { fetchTurnUpdates, getGameState, streamStartAdventure, streamPlayerAction, getCombatState, makeAttack, moveCombatant, resolveEnemyTurn, nextTurn, getWorldMap, travelToRegion, createSaveSlot, listSaveSlots, loadSaveSlot, deleteSaveSlot, getRestInfo, shortRest, longRest, getEquipmentCombatStats, getCharacterFeats, getTTSStatus, narrateLatest, cachedAudioUrl, getGameImages } from '../stores/api'
import { useGameStore } from '../stores/gameStore'
import type { CombatState, StoryEntry, Attack, WorldMapData, SaveSlotSummary, RestInfo, CombatActionResult, EquipmentCombatStats, CharacterFeatsResponse, SkillCheckResolution, GameEvent, GeneratedImage } from '../types'
import SkillCheckResolutionCard from '../components/SkillCheckResolutionCard'
import GameEventRenderer from '../components/GameEventRenderer'
import MarkdownProse from '../components/MarkdownProse'
import { shouldCollapse } from '../utils/gameEvents'
import { attacksPerAction, formatAttackDamage, visibleAttacks } from '../utils/attacks'
import BattleMap from '../components/BattleMap'
import DiceTray from '../components/DiceTray'
import ThemeToggle from '../components/ThemeToggle'
import CharacterSheetWorkspace from '../components/CharacterSheetWorkspace'
import QuestLogWorkspace from '../components/QuestLogWorkspace'
import InventoryPanel from '../components/InventoryPanel'
import QuestLogPanel from '../components/QuestLogPanel'

/** A GameEvent tagged with a stable client-side uid for collapse tracking. */
interface TrackedGameEvent {
  uid: number
  event: GameEvent
}

// Lazy-load all overlay/panel components for code-splitting. These only load when
// the user opens the corresponding overlay (e.g., clicking "Mounts", "Voice", etc.).
// The modal chrome renders immediately; the Suspense fallback shows inside while
// the chunk loads.
const CombatTracker = lazy(() => import('../components/CombatTracker'))
const WorldMap = lazy(() => import('../components/WorldMap'))
const SkillsPanel = lazy(() => import('../components/SkillsPanel'))
const ShopPanel = lazy(() => import('../components/ShopPanel'))
const BackgroundPanel = lazy(() => import('../components/BackgroundPanel'))
const AlignmentPanel = lazy(() => import('../components/AlignmentPanel'))
const LanguagesPanel = lazy(() => import('../components/LanguagesPanel'))
const EnvironmentPanel = lazy(() => import('../components/EnvironmentPanel'))
const CombatActionsPanel = lazy(() => import('../components/CombatActionsPanel'))
const TrapsPanel = lazy(() => import('../components/TrapsPanel'))
const SocialPanel = lazy(() => import('../components/SocialPanel'))
const DowntimePanel = lazy(() => import('../components/DowntimePanel'))
const SpellsPanel = lazy(() => import('../components/SpellsPanel'))
const FeatsPanel = lazy(() => import('../components/FeatsPanel'))
const SubclassPanel = lazy(() => import('../components/SubclassPanel'))
const ExhaustionPanel = lazy(() => import('../components/ExhaustionPanel'))
const SurvivalPanel = lazy(() => import('../components/SurvivalPanel'))
const MountsPanel = lazy(() => import('../components/MountsPanel'))
const SavingThrowsPanel = lazy(() => import('../components/SavingThrowsPanel'))
const ImagePanel = lazy(() => import('../components/ImagePanel'))
const VoicePanel = lazy(() => import('../components/VoicePanel'))
const LegendaryPanel = lazy(() => import('../components/LegendaryPanel'))

// Shared loading fallback for lazy-loaded panels
const PanelLoader = () => (
  <div className="text-parchment-400 animate-pulse text-center py-8">Loading…</div>
)

// Display labels for the canonical nine alignment ids (for the sidebar).
const ALIGNMENT_LABELS: Record<string, string> = {
  lawful_good: 'Lawful Good',
  neutral_good: 'Neutral Good',
  chaotic_good: 'Chaotic Good',
  lawful_neutral: 'Lawful Neutral',
  neutral: 'True Neutral',
  chaotic_neutral: 'Chaotic Neutral',
  lawful_evil: 'Lawful Evil',
  neutral_evil: 'Neutral Evil',
  chaotic_evil: 'Chaotic Evil',
}

// --- Collapsible sidebar helper components ---

function SidebarGroup({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <div className="text-parchment-500 text-xs font-semibold uppercase tracking-wide mb-1.5 px-1">
        {label}
      </div>
      <div className="space-y-1">
        {children}
      </div>
    </div>
  )
}

function SidebarButton({
  icon, label, onClick, title, badge, disabled, ring,
}: {
  icon: IconName
  label: string
  onClick: () => void
  title: string
  badge?: string
  disabled?: boolean
  ring?: boolean
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      title={title}
      className={`w-full flex items-center gap-2 px-3 py-2.5 min-h-[2.5rem] rounded-lg text-sm transition-all duration-150
        ${disabled
          ? 'opacity-40 cursor-not-allowed bg-parchment-900/40 text-parchment-500'
          : 'bg-parchment-900/40 text-parchment-200 hover:bg-blood-700/30 hover:text-parchment-50 hover:translate-x-1'
        }
        ${ring ? 'ring-1 ring-arcane-400/70' : ''}`}
    >
      <Icon name={icon} size={18} className="shrink-0 text-gold-400" />
      <span className="flex-1 text-left truncate">{label}</span>
      {badge && (
        <span className="text-xs font-fantasy bg-gold-600 text-parchment-900 rounded-full px-1.5 py-0.5 min-w-[1.25rem] text-center">
          {badge}
        </span>
      )}
    </button>
  )
}

export default function GameView() {
  const { gameId } = useParams<{ gameId: string }>()
  const gid = parseInt(gameId || '0')

  const { gameState, story, combatState, setGameState, setCombatState, addToStory, setStory, loading, setLoading, error, setError, autoNarrate } = useGameStore()
  const [actionInput, setActionInput] = useState('')
  const [streamingText, setStreamingText] = useState('')
  const [actionSuggestions, setActionSuggestions] = useState<string[]>([])
  const [skillCheckResolution, setSkillCheckResolution] = useState<SkillCheckResolution | null>(null)
  // Game events carry a stable client-side uid so collapse/expand overrides
  // survive dismissals (which otherwise shift array indices). Reset each turn.
  const [gameEvents, setGameEvents] = useState<TrackedGameEvent[]>([])
  const eventUidRef = useRef(0)
  const trackEvent = useCallback((e: GameEvent): TrackedGameEvent => ({ uid: eventUidRef.current++, event: e }), [])
  // Collapse-by-default: the last EXPAND_RECENT events stay expanded; older
  // ones collapse to a one-liner. Users can expand/collapse individually.
  const EXPAND_RECENT = 2
  const [expandedEvents, setExpandedEvents] = useState<Set<number>>(new Set())
  const [collapsedEvents, setCollapsedEvents] = useState<Set<number>>(new Set())
  const [showMap, setShowMap] = useState(false)
  const [worldMap, setWorldMap] = useState<WorldMapData | null>(null)
  const [mapLoading, setMapLoading] = useState(false)
  const [showSaves, setShowSaves] = useState(false)
  const [saveSlots, setSaveSlots] = useState<SaveSlotSummary[]>([])
  const [newSaveName, setNewSaveName] = useState('')
  const [saveBusy, setSaveBusy] = useState(false)
  const [showRest, setShowRest] = useState(false)
  const [restInfo, setRestInfo] = useState<RestInfo | null>(null)
  const [restBusy, setRestBusy] = useState(false)
  const [restResult, setRestResult] = useState<string | null>(null)
  const [showSkills, setShowSkills] = useState(false)
  const [showShop, setShowShop] = useState(false)
  const [showInventory, setShowInventory] = useState(false)
  const [showBackground, setShowBackground] = useState(false)
  const [showAlignment, setShowAlignment] = useState(false)
  const [showLanguages, setShowLanguages] = useState(false)
  const [showEnvironment, setShowEnvironment] = useState(false)
  const [showActions, setShowActions] = useState(false)
  const [showSpells, setShowSpells] = useState(false)
  const [showFeats, setShowFeats] = useState(false)
  const [showSubclass, setShowSubclass] = useState(false)
  const [showExhaustion, setShowExhaustion] = useState(false)
  const [showSurvival, setShowSurvival] = useState(false)
  const [showSavingThrows, setShowSavingThrows] = useState(false)
  const [showTraps, setShowTraps] = useState(false)
  const [showSocial, setShowSocial] = useState(false)
  const [showDowntime, setShowDowntime] = useState(false)
  const [showMounts, setShowMounts] = useState(false)
  const [showImages, setShowImages] = useState(false)
  const [showVoice, setShowVoice] = useState(false)
  const [showLegendary, setShowLegendary] = useState(false)
  const [showQuests, setShowQuests] = useState(false)
  const [selectedBattleEnemyId, setSelectedBattleEnemyId] = useState<string | null>(null)
  const [equipmentStats, setEquipmentStats] = useState<EquipmentCombatStats | null>(null)
  const [featStatus, setFeatStatus] = useState<CharacterFeatsResponse | null>(null)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [activeTab, setActiveTab] = useState<'chronicle' | 'sheet' | 'quests'>('chronicle')
  const [combatBusy, setCombatBusy] = useState(false)
  const [sceneCollapsed, setSceneCollapsed] = useState(false)
  const [suggestionsLoading, setSuggestionsLoading] = useState(false)
  // Load resilience: a failed game fetch must not trap the player on an
  // endless "Loading…" screen. `loadAttempt` re-runs the load effect on retry.
  const [loadAttempt, setLoadAttempt] = useState(0)
  const [loadError, setLoadError] = useState<string | null>(null)
  // Latest cached scene illustration for this game (reused, never generated
  // here) so the story view can show contextual artwork for free.
  const [sceneImage, setSceneImage] = useState<GeneratedImage | null>(null)
  const promptRef = useRef<HTMLTextAreaElement>(null)

  // Voice narration (TTS) auto-narration state. `ttsConfigured` is fetched
  // once per game so we know whether auto-narration can do anything. The
  // audio element is rendered once and its src swapped per narration.
  const [ttsConfigured, setTTSConfigured] = useState(false)
  const autoNarrateRef = useRef<HTMLAudioElement | null>(null)
  // Streamed-turn lifecycle. One active turn at a time, identified by a
  // token: unmount / gid change aborts its fetch and invalidates every
  // late chunk, `done`, and post-stream refresh from the old turn.
  const updatesRef = useRef<AbortController | null>(null)
  const activeTurnRef = useRef<AbortController | null>(null)
  const beginTurn = (): AbortController | null => {
    if (activeTurnRef.current) return null
    updatesRef.current?.abort()
    const token = new AbortController()
    activeTurnRef.current = token
    return token
  }
  const isCurrentTurn = (token: AbortController) => activeTurnRef.current === token
  const finishTurn = (token: AbortController) => {
    if (activeTurnRef.current === token) activeTurnRef.current = null
  }
  // Chunks accumulate in a ref and flush to state at most once per frame,
  // instead of re-rendering the whole view (and re-scrolling) per token.
  const streamingRef = useRef('')
  const streamRafRef = useRef<number | null>(null)
  const cancelStreamingFlush = useCallback(() => {
    if (streamRafRef.current !== null) {
      cancelAnimationFrame(streamRafRef.current)
      streamRafRef.current = null
    }
  }, [])
  const scheduleStreamingFlush = useCallback(() => {
    if (streamRafRef.current !== null) return
    streamRafRef.current = requestAnimationFrame(() => {
      streamRafRef.current = null
      setStreamingText(streamingRef.current)
    })
  }, [])
  const resetStreamingText = useCallback(() => {
    cancelStreamingFlush()
    streamingRef.current = ''
    setStreamingText('')
  }, [cancelStreamingFlush])
  const appendStreamingChunk = (token: AbortController, chunk: string) => {
    if (!isCurrentTurn(token)) return
    streamingRef.current += chunk
    scheduleStreamingFlush()
  }

  // Load game state and combat state
  useEffect(() => {
    // StrictMode double-invokes effects in dev. Guard with an ignore flag so
    // the discarded first invocation doesn't launch a second opening-narration
    // stream or double-add the story log on reload. Cleanup also aborts any
    // in-flight turn so its chunks can't land in the remounted view.
    let ignore = false

    // Reset all per-game state when the game ID changes. The Zustand store
    // persists across component unmount/remount, so without this reset the
    // story array from a previous game leaks into the new one — making a fresh
    // campaign appear to "pick up from where another character left off."
    setError(null)
    setActionInput('')
    setStory([])
    setGameState(null)
    setCombatState(null)
    setLoadError(null)
    setActionSuggestions([])
    setSuggestionsLoading(false)
    setSkillCheckResolution(null)
    setGameEvents([])
    resetStreamingText()

    const loadState = async () => {
      try {
        const state = await getGameState(gid)
        if (ignore) return
        setGameState(state)

        // Combat state is optional: if it fails, still show the adventure.
        try {
          const combat = await getCombatState(gid)
          if (!ignore) setCombatState(combat)
        } catch {
          /* no combat state available */
        }

        if (ignore) return
        if (state.story_log.length === 0) {
          handleStart()
        } else {
          // Replace (not append) — the store was cleared above.
          setStory(state.story_log as StoryEntry[])
        }
      } catch {
        if (ignore) return
        setLoadError('Failed to load this adventure. Check that the game server is running, then try again.')
      }
    }

    loadState()
    return () => {
      ignore = true
      updatesRef.current?.abort()
      if (activeTurnRef.current) {
        activeTurnRef.current.abort()
        setLoading(false)
      }
      activeTurnRef.current = null
      cancelStreamingFlush()
    }
  }, [gid, loadAttempt])

  // Check whether voice narration (TTS) is configured once per game. This
  // gates auto-narration so we don't fire doomed requests when no TTS key is
  // set. Non-fatal — auto-narration simply stays silent if it fails.
  useEffect(() => {
    if (!gid) return
    getTTSStatus(gid)
      .then((s) => setTTSConfigured(s.configured))
      .catch(() => { /* TTS optional */ })
  }, [gid])

  // Contextual scene artwork: reuse images already cached for this game (a
  // plain GET). Generation stays manual in the Image Studio so opening a game
  // never triggers a paid image API call.
  const refreshSceneArtwork = useCallback(async () => {
    if (!gid) return
    try {
      const gallery = await getGameImages(gid)
      const scenes = gallery.images.filter((img) => img.type === 'scene')
      setSceneImage(scenes.length > 0 ? scenes[scenes.length - 1] : null)
    } catch {
      /* artwork is decorative; ignore failures */
    }
  }, [gid])

  useEffect(() => {
    refreshSceneArtwork()
  }, [refreshSceneArtwork])

  // Auto-narrate the most recent DM narration: synthesize it server-side,
  // cache it, and play the resulting audio. Called after each new DM
  // narration lands in the story. Silent no-op when the preference is off,
  // when TTS isn't configured, or on any error (never disrupts gameplay).
  const maybeAutoNarrate = useCallback(async () => {
    if (!autoNarrate || !ttsConfigured || !gid) return
    try {
      const result = await narrateLatest(gid)
      const audioId = result?.audio?.id
      if (audioId && autoNarrateRef.current) {
        autoNarrateRef.current.src = cachedAudioUrl(gid, audioId)
        autoNarrateRef.current.play().catch(() => {
          /* autoplay can be blocked before a user gesture — ignore */
        })
      }
    } catch {
      /* non-fatal: narration synthesis is best-effort */
    }
  }, [autoNarrate, ttsConfigured, gid])

  // Fetch equipment-derived combat stats (AC, weapon attacks) once the
  // character is known. These reflect the character's equipped gear.
  useEffect(() => {
    if (!gameState?.character?.id) return
    getEquipmentCombatStats(gameState.character.id)
      .then(setEquipmentStats)
      .catch(() => { /* equipment stats are informational; ignore failures */ })
  }, [gameState?.character?.id])

  // Re-fetch equipment stats after inventory changes (equip/unequip/use) so
  // the sidebar AC + weapon reflect the new loadout.
  const refreshEquipmentStats = async () => {
    if (!gameState?.character?.id) return
    try {
      const stats = await getEquipmentCombatStats(gameState.character.id)
      setEquipmentStats(stats)
    } catch {
      /* informational */
    }
  }

  // Fetch the feat/ASI summary (learned-feat count + ASIs available) so the
  // sidebar can surface it. ASI availability changes with level-ups and when a
  // feat is learned, so this is refreshed after feats panel changes too.
  const refreshFeatStatus = async () => {
    if (!gameState?.character?.id) return
    try {
      const fs = await getCharacterFeats(gameState.character.id)
      setFeatStatus(fs)
    } catch {
      /* informational */
    }
  }

  // Fetch feat/ASI summary once the character is known, and again whenever the
  // character levels up (ASI availability is gated by level milestones).
  useEffect(() => {
    if (!gameState?.character?.id) return
    refreshFeatStatus()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [gameState?.character?.id, gameState?.character?.level])

  const handleStart = async () => {
    const token = beginTurn()
    if (!token) return
    setError(null)
    setLoading(true)
    setSuggestionsLoading(false)
    resetStreamingText()
    setActionSuggestions([])
    try {
      await streamStartAdventure(
        gid,
        (chunk) => appendStreamingChunk(token, chunk),
        (suggestions, activeQuests) => {
          if (!isCurrentTurn(token)) return
          setActionSuggestions(suggestions)
          if (Array.isArray(activeQuests)) {
            const current = useGameStore.getState().gameState
            if (current) {
              useGameStore.getState().setGameState({
                ...current,
                game_state: { ...current.game_state, active_quests: activeQuests },
              })
            }
          }
        },
        token.signal,
      )
      if (!isCurrentTurn(token)) return
      // Commit once, only after `done` — consumeSSEStream throws on error
      // events and truncated streams.
      addToStory({ role: 'dm', content: streamingRef.current, timestamp: new Date().toISOString() })
      resetStreamingText()
      maybeAutoNarrate()
    } catch {
      if (!isCurrentTurn(token)) return
      resetStreamingText()
      setError('Failed to start adventure')
    } finally {
      if (isCurrentTurn(token)) {
        setLoading(false)
        finishTurn(token)
      }
    }
  }

  const handleAction = async (overrideAction?: string) => {
    const text = (overrideAction ?? actionInput).trim()
    if (!text || loading) return
    const token = beginTurn()
    if (!token) return
    const action = text
    const optimisticEntry: StoryEntry = { role: 'player', content: action, timestamp: new Date().toISOString() }
    if (overrideAction === undefined) setActionInput('')
    setActionSuggestions([])
    setSuggestionsLoading(false)
    setSkillCheckResolution(null)
    setGameEvents([])
    setExpandedEvents(new Set())
    setCollapsedEvents(new Set())
    addToStory(optimisticEntry)
    setError(null)
    setLoading(true)
    resetStreamingText()
    try {
      let committed = false
      let receivedEvents = 0
      await streamPlayerAction(
        gid,
        action,
        (chunk) => appendStreamingChunk(token, chunk),
        async (combatActive, suggestions, resolution, events, turn) => {
          if (!isCurrentTurn(token)) return
          if (turn) {
            useGameStore.getState().commitTurn(turn, optimisticEntry)
            committed = true
            updatesRef.current = token
            setSuggestionsLoading(true)
            void fetchTurnUpdates(gid, turn.id, token.signal).then((result) => {
              const store = useGameStore.getState()
              if (token.signal.aborted || result.turn_id !== store.lastTurn) return
              store.applyUpdates(result)
              setActionSuggestions(result.action_suggestions)
            }).catch(() => {
              // The mechanical turn is committed. The next action joins any pending analysis.
            }).finally(() => {
              if (!token.signal.aborted && updatesRef.current === token) {
                setSuggestionsLoading(false)
              }
            })
          } else if (combatActive) {
            // Single combat refresh for the turn, awaited by the SSE client
            // so it cannot race the commit below.
            const combat = await getCombatState(gid)
            if (!isCurrentTurn(token)) return
            setCombatState(combat)
          } else {
            setCombatState(null)
          }
          setActionSuggestions(suggestions)
          setSkillCheckResolution(resolution ?? null)
          // Keep existing event IDs, appending only the missing tail.
          if (events && events.length > receivedEvents) {
            const missing = events.slice(receivedEvents).map(trackEvent)
            setGameEvents((previous) => [...previous, ...missing])
          }
        },
        (event) => {
          if (!isCurrentTurn(token)) return
          receivedEvents++
          const tracked = trackEvent(event)
          setGameEvents((prev) => [...prev, tracked])
        },
        token.signal,
      )
      if (!isCurrentTurn(token)) return
      if (!committed) addToStory({ role: 'dm', content: streamingRef.current, timestamp: new Date().toISOString() })
      resetStreamingText()
      maybeAutoNarrate()
    } catch {
      if (!isCurrentTurn(token)) return
      resetStreamingText()
      setActionSuggestions([])
      setSkillCheckResolution(null)
      setGameEvents([])
      // A commit can succeed even if the terminal event is lost. Restore
      // the saved story independently of the combat endpoint.
      try {
        const [state, combat] = await Promise.all([
          getGameState(gid), getCombatState(gid).catch(() => null),
        ])
        if (!isCurrentTurn(token)) return
        setGameState(state)
        setStory(state.story_log as StoryEntry[])
        setCombatState(combat)
      } catch {
        if (isCurrentTurn(token)) {
          setStory(useGameStore.getState().story.filter((entry) => entry !== optimisticEntry))
        }
      }
      if (!isCurrentTurn(token)) return
      setError('The DM falters... (error processing action)')
    } finally {
      if (isCurrentTurn(token)) {
        setLoading(false)
        finishTurn(token)
      }
    }
  }

  const syncCombatFromEncounter = (enc: CombatState['encounter'], active: boolean, winner?: 'player' | 'enemy' | null, currentTurnId?: string | null, round?: number) => {
    const turnId = currentTurnId ?? (enc?.turn_order_ids?.[enc.current_turn_index ?? 0] ?? null)
    const turnName = enc?.combatants.find((c) => c.id === turnId)?.name
    setCombatState({
      in_combat: active,
      is_active: active,
      winner,
      round: round ?? enc?.round_number,
      current_turn: turnName,
      current_turn_id: turnId ?? undefined,
      encounter: enc,
    })
  }

  const handleAttack = async (attackerId: string, targetId: string, attack: Attack, enforceRange = false) => {
    if (combatBusy) return
    setCombatBusy(true)
    setError(null)
    try {
      const result = await makeAttack(gid, attackerId, targetId, attack.name, false, false, enforceRange)
      addToStory({
        role: 'system',
        content: result.result.description,
        timestamp: new Date().toISOString(),
      })
      syncCombatFromEncounter(result.encounter, result.combat_active, result.winner)
      if (!result.combat_active && result.winner) {
        addToStory({
          role: 'system',
          content: result.winner === 'player'
            ? 'Victory! You have defeated all enemies!'
            : 'You have been defeated...',
          timestamp: new Date().toISOString(),
        })
      }
    } catch (err: unknown) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
      setError(detail || 'Attack failed')
    } finally {
      setCombatBusy(false)
    }
  }

  const handleMove = async (toX: number, toY: number) => {
    if (combatBusy) return
    setCombatBusy(true)
    setError(null)
    try {
      const result = await moveCombatant(gid, 'player', toX, toY)
      addToStory({
        role: 'system',
        content: result.result.description,
        timestamp: new Date().toISOString(),
      })
      syncCombatFromEncounter(result.encounter, result.combat_active, null, result.current_turn_id, result.round)
    } catch (err: unknown) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
      setError(detail || 'Could not move to that square')
    } finally {
      setCombatBusy(false)
    }
  }

  const handleResolveEnemyTurn = async () => {
    if (combatBusy) return
    setCombatBusy(true)
    setError(null)
    try {
      const result = await resolveEnemyTurn(gid)
      addToStory({
        role: 'system',
        content: result.description,
        timestamp: new Date().toISOString(),
      })
      syncCombatFromEncounter(result.encounter, result.combat_active, result.winner, result.current_turn_id, result.round)
      const state = await getGameState(gid).catch(() => null)
      if (state) setGameState(state)
      if (!result.combat_active && result.winner) {
        addToStory({
          role: 'system',
          content: result.winner === 'player'
            ? 'Victory! You have defeated all enemies!'
            : 'You have been defeated...',
          timestamp: new Date().toISOString(),
        })
      }
    } catch (err: unknown) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
      setError(detail || 'Enemy turn failed')
    } finally {
      setCombatBusy(false)
    }
  }

  const handleNextTurn = async () => {
    if (combatBusy) return
    setCombatBusy(true)
    try {
      const result = await nextTurn(gid)
      const combat = await getCombatState(gid)
      setCombatState(combat)
      if (result.combat_over && result.winner) {
        addToStory({
          role: 'system',
          content: result.winner === 'player'
            ? 'Victory! You have defeated all enemies!'
            : 'You have been defeated...',
          timestamp: new Date().toISOString(),
        })
      }
    } catch {
      setError('Failed to advance turn')
    } finally {
      setCombatBusy(false)
    }
  }

  const currentTurnCombatant = combatState?.encounter?.combatants.find(c => c.id === combatState.current_turn_id)
  const isPlayerTurn = currentTurnCombatant?.side === 'player'
  const inCombat = Boolean(combatState?.in_combat && combatState?.is_active)

  // Handle a combat action result (Grapple, Shove, Dodge, etc.): update the
  // story log and refresh combat state from the returned encounter.
  const handleCombatAction = (result: CombatActionResult) => {
    addToStory({
      role: 'system',
      content: result.result.description,
      timestamp: new Date().toISOString(),
    })
    setCombatState({
      in_combat: result.combat_active,
      is_active: result.combat_active,
      winner: result.winner,
      encounter: result.encounter,
    })
    if (!result.combat_active && result.winner) {
      addToStory({
        role: 'system',
        content: result.winner === 'player'
          ? '🎉 Victory! You have defeated all enemies!'
          : '💀 You have been defeated...',
        timestamp: new Date().toISOString(),
      })
    }
  }

  const hpColor = (pct: number) =>
    pct > 50 ? 'bg-leaf-600' : pct > 25 ? 'bg-amber-600' : 'bg-blood-600'

  const handleOpenMap = async () => {
    setShowMap(true)
    setMapLoading(true)
    try {
      const mapData = await getWorldMap(gid)
      setWorldMap(mapData)
    } catch {
      setError('Failed to load map')
      setShowMap(false)
    }
    setMapLoading(false)
  }

  const handleTravel = async (regionId: string) => {
    if (mapLoading) return
    setMapLoading(true)
    try {
      const result = await travelToRegion(gid, regionId)
      // Refresh the map + game state.
      const [mapData, state] = await Promise.all([getWorldMap(gid), getGameState(gid)])
      setWorldMap(mapData)
      setGameState(state)
      // Surface the travel outcome in the story log.
      if (result.success) {
        addToStory({
          role: 'system',
          content: result.encounter_triggered
            ? `🗺️ ${result.message}${result.encounter_danger ? ` (${result.encounter_danger})` : ''}`
            : `🗺️ ${result.message}`,
          timestamp: new Date().toISOString(),
        })
      } else {
        setError(result.message)
      }
    } catch {
      setError('Travel failed')
    }
    setMapLoading(false)
  }

  const refreshSaves = async () => {
    try {
      const slots = await listSaveSlots(gid)
      setSaveSlots(slots)
    } catch {
      setError('Failed to load saves')
    }
  }

  const handleOpenSaves = async () => {
    setShowSaves(true)
    await refreshSaves()
  }

  const handleCreateSave = async () => {
    const name = newSaveName.trim() || `Save ${new Date().toLocaleString()}`
    setSaveBusy(true)
    try {
      await createSaveSlot(gid, name)
      setNewSaveName('')
      await refreshSaves()
    } catch {
      setError('Failed to create save')
    }
    setSaveBusy(false)
  }

  const handleLoadSave = async (slotId: number) => {
    setSaveBusy(true)
    try {
      await loadSaveSlot(gid, slotId)
      // Reload the full game + combat state after restoring.
      const [state, combat] = await Promise.all([getGameState(gid), getCombatState(gid)])
      setGameState(state)
      setCombatState(combat)
      // Reset the story panel with the restored log.
      setStory([...state.story_log])
      setShowSaves(false)
      addToStory({ role: 'system', content: '💾 Game restored from save.', timestamp: new Date().toISOString() })
    } catch {
      setError('Failed to load save')
    }
    setSaveBusy(false)
  }

  const handleDeleteSave = async (slotId: number) => {
    setSaveBusy(true)
    try {
      await deleteSaveSlot(gid, slotId)
      await refreshSaves()
    } catch {
      setError('Failed to delete save')
    }
    setSaveBusy(false)
  }

  const isSpellcaster = Boolean(
    gameState?.character?.char_class &&
    ['wizard', 'sorcerer', 'warlock', 'cleric', 'druid', 'bard', 'paladin', 'ranger'].includes(
      gameState.character.char_class.toLowerCase(),
    ),
  )

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      if (showActions) return // CombatActionsPanel handles its own Escape
      if (showSpells) { setShowSpells(false); return }
      if (showMap && !mapLoading) { setShowMap(false); return }
      if (showSaves && !saveBusy) { setShowSaves(false); return }
      if (showRest && !restBusy) { setShowRest(false); return }
      if (showSkills) { setShowSkills(false); return }
      if (showShop) { setShowShop(false); return }
      if (showInventory) { setShowInventory(false); return }
      if (showBackground) { setShowBackground(false); return }
      if (showAlignment) { setShowAlignment(false); return }
      if (showLanguages) { setShowLanguages(false); return }
      if (showEnvironment) { setShowEnvironment(false); return }
      if (showFeats) { setShowFeats(false); return }
      if (showSubclass) { setShowSubclass(false); return }
      if (showExhaustion) { setShowExhaustion(false); return }
      if (showSurvival) { setShowSurvival(false); return }
      if (showSavingThrows) { setShowSavingThrows(false); return }
      if (showTraps) { setShowTraps(false); return }
      if (showSocial) { setShowSocial(false); return }
      if (showDowntime) { setShowDowntime(false); return }
      if (showMounts) { setShowMounts(false); return }
      if (showImages) { setShowImages(false); return }
      if (showVoice) { setShowVoice(false); return }
      if (showLegendary) { setShowLegendary(false); return }
      if (showQuests) { setShowQuests(false); return }
      if (sidebarOpen) { setSidebarOpen(false); return }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [
    showActions, showSpells, showMap, mapLoading, showSaves, saveBusy, showRest, restBusy,
    showSkills, showShop, showInventory, showBackground, showAlignment, showLanguages,
    showEnvironment, showFeats, showSubclass, showExhaustion, showSurvival,
    showSavingThrows, showTraps, showSocial, showDowntime, showMounts, showImages,
    showVoice, showLegendary, showQuests, sidebarOpen,
  ])

  const handleOpenRest = async () => {
    setShowRest(true)
    setRestResult(null)
    try {
      const info = await getRestInfo(gid)
      setRestInfo(info)
    } catch {
      setError('Failed to load rest info')
    }
  }

  const refreshAfterRest = async () => {
    const [state, info] = await Promise.all([getGameState(gid), getRestInfo(gid)])
    setGameState(state)
    setRestInfo(info)
  }

  const handleShortRest = async () => {
    if (restBusy) return
    setRestBusy(true)
    setRestResult(null)
    try {
      const result = await shortRest(gid)
      await refreshAfterRest()
      if (result.success) {
        const rollSummary = result.rolls
          .map((r) => `d${r.faces}: ${r.roll}${r.modifier >= 0 ? '+' : ''}${r.modifier}=${r.total}`)
          .join(', ')
        setRestResult(`✦ ${result.message} (${rollSummary})`)
        addToStory({ role: 'system', content: `campfire 🔥 Short rest — ${result.message}`, timestamp: new Date().toISOString() })
      } else {
        setRestResult(result.message)
      }
    } catch {
      setError('Short rest failed')
    }
    setRestBusy(false)
  }

  const handleLongRest = async () => {
    if (restBusy) return
    setRestBusy(true)
    setRestResult(null)
    try {
      const result = await longRest(gid)
      await refreshAfterRest()
      setRestResult(`✦ ${result.message}`)
      addToStory({ role: 'system', content: `🌙 Long rest — ${result.message}`, timestamp: new Date().toISOString() })
    } catch {
      setError('Long rest failed')
    }
    setRestBusy(false)
  }

  if (!gameState) {
    return (
      <div className="flex items-center justify-center min-h-screen p-4">
        {loadError ? (
          <div className="panel max-w-md w-full text-center animate-scale-in" role="alert">
            <div className="text-5xl mb-3" aria-hidden="true">🕯️</div>
            <h1 className="font-fantasy text-2xl text-parchment-200 mb-2">The trail goes cold</h1>
            <p className="text-parchment-400 text-sm mb-5 break-words">{loadError}</p>
            <div className="flex flex-col sm:flex-row gap-2 justify-center">
              <button className="btn-primary" onClick={() => setLoadAttempt((n) => n + 1)}>
                Try again
              </button>
              <Link to="/" className="btn-secondary text-center">
                Return home
              </Link>
            </div>
          </div>
        ) : (
          <div className="text-parchment-400 text-xl animate-pulse" role="status">
            Loading adventure...
          </div>
        )}
      </div>
    )
  }

  return (
    <div
      className={
        activeTab === 'chronicle' && !inCombat
          ? 'min-h-screen lg:h-dvh lg:overflow-hidden flex flex-col bg-surface text-on-surface view-enter pb-14 md:pb-0'
          : 'min-h-screen flex flex-col bg-surface text-on-surface view-enter pb-14 md:pb-0'
      }
    >
      {/* Hidden audio element drives auto-narration playback. */}
      <audio ref={autoNarrateRef} className="hidden" />

      {/* Sticky Slate Chronicle App Shell Header */}
      <header className="sticky top-0 z-30 border-b border-outline-variant bg-surface-lowest px-3 sm:px-6 py-2">
        <div className="mx-auto max-w-7xl flex items-center justify-between gap-3">
          {/* Left: Back + Campaign Title */}
          <div className="flex items-center gap-2 sm:gap-3 min-w-0">
            <Link
              to="/"
              className="text-on-surface-variant hover:text-primary text-xs sm:text-sm font-bold shrink-0 rounded px-1 -ml-1 transition-colors"
            >
              ← Leave
            </Link>
            <span className="text-outline-variant hidden sm:inline" aria-hidden="true">/</span>
            <div className="flex items-center gap-2 min-w-0">
              <Icon name="book" size={18} className="text-primary shrink-0 hidden sm:inline" />
              <h1 className="font-headline text-lg sm:text-2xl font-bold text-on-surface truncate">
                {gameState.world.name}
              </h1>
            </div>
            <span className="hidden xl:inline font-mono text-xs text-on-surface-variant tabular-nums shrink-0">
              Act {gameState.current_act}
            </span>
          </div>

          {/* Center: Primary Workspace Tabs (Desktop) */}
          <nav aria-label="Primary" className="hidden md:flex items-center gap-1">
            {([
              { id: 'chronicle', label: 'Chronicle' },
              { id: 'sheet', label: 'Character & Gear' },
              { id: 'quests', label: 'Quests' },
            ] as const).map((tab) => {
              const active = activeTab === tab.id
              return (
                <button
                  key={tab.id}
                  type="button"
                  aria-current={active ? 'page' : undefined}
                  onClick={() => setActiveTab(tab.id)}
                  className={`px-3 py-1.5 rounded text-xs font-bold transition-colors duration-state-change ease-state-change ${
                    active
                      ? 'bg-surface-variant text-primary'
                      : 'text-on-surface-variant hover:bg-surface-low hover:text-on-surface'
                  }`}
                >
                  {tab.label}
                </button>
              )
            })}
          </nav>

          {/* Right: Status pill, Theme Toggle, Sheets drawer button */}
          <div className="flex items-center gap-2 shrink-0">
            {inCombat && (
              <div className="hidden sm:flex items-center gap-1.5 rounded border border-outline-variant bg-surface-low px-2.5 py-1">
                <span className="h-2 w-2 rounded-full bg-secondary" aria-hidden="true" />
                <span className="font-mono text-xs font-medium text-on-surface tabular-nums">
                  Round {combatState?.round || combatState?.encounter?.round_number || 1}
                  {currentTurnCombatant ? ` · ${currentTurnCombatant.name}` : ''}
                </span>
              </div>
            )}
            <ThemeToggle />
            <button
              type="button"
              className="btn-secondary text-xs sm:text-sm px-2.5 sm:px-3 py-1.5 shrink-0"
              onClick={() => setSidebarOpen((v) => !v)}
              title="Open character sheet & tools"
              aria-expanded={sidebarOpen}
            >
              <InlineIcon name="book" /> Sheets
            </button>
          </div>
        </div>
      </header>

      {/* Collapsible Sidebar — slides in from the left */}
      {sidebarOpen && (
        <div className="fixed inset-0 z-40 lg:z-40">
          <div
            className="absolute inset-0 bg-black/50"
            onClick={() => setSidebarOpen(false)}
          />
          <aside
            className="absolute left-0 top-0 bottom-0 w-72 max-w-[85vw] bg-surface-lowest border-r border-outline-variant overflow-y-auto z-50 animate-slide-up shadow-lg"
            aria-label="Game tools"
          >
            <div className="sticky top-0 bg-surface-lowest border-b border-outline-variant px-4 py-3 flex items-center justify-between">
              <span className="font-headline text-xl font-bold text-on-surface">Character Sheet</span>
              <button
                onClick={() => setSidebarOpen(false)}
                className="text-on-surface-variant hover:text-on-surface text-xl leading-none p-1"
                aria-label="Close tools"
              >
                ✕
              </button>
            </div>
            <div className="p-3 space-y-5">
              <SidebarGroup label="Character">
                <SidebarButton icon="scroll" label="Skills" onClick={() => { setShowSkills(true); setSidebarOpen(false) }} title="View skills & roll checks" />
                <SidebarButton icon="shield" label="Saves" onClick={() => { setShowSavingThrows(true); setSidebarOpen(false) }} title="Saving throws" />
                <SidebarButton icon="star" label="Feats" onClick={() => { setShowFeats(true); setSidebarOpen(false) }} title="Feats & ASI" badge={featStatus?.asi_available ? `${featStatus.asi_available}` : undefined} />
                <SidebarButton icon="sword" label="Subclass" onClick={() => { setShowSubclass(true); setSidebarOpen(false) }} title="Archetype" />
                <SidebarButton icon="user" label="Origin" onClick={() => { setShowBackground(true); setSidebarOpen(false) }} title="Background" />
                <SidebarButton icon="compass" label="Alignment" onClick={() => { setShowAlignment(true); setSidebarOpen(false) }} title="Alignment" />
                <SidebarButton icon="chat" label="Tongues" onClick={() => { setShowLanguages(true); setSidebarOpen(false) }} title="Languages" />
              </SidebarGroup>

              <SidebarGroup label="Magic & Gear">
                <SidebarButton icon="wand" label="Spells" onClick={() => { setShowSpells(true); setSidebarOpen(false) }} title="Spellbook" />
                <SidebarButton icon="backpack" label="Inventory" onClick={() => { setShowInventory(true); setSidebarOpen(false) }} title="Inventory" />
                <SidebarButton icon="coin" label="Shop" onClick={() => { setShowShop(true); setSidebarOpen(false) }} title="Shop" disabled={inCombat} />
              </SidebarGroup>

              <SidebarGroup label="Adventure">
                <SidebarButton icon="map" label="Map" onClick={() => { handleOpenMap(); setSidebarOpen(false) }} title="World map" disabled={inCombat} />
                <SidebarButton icon="book" label="Quests" onClick={() => { setShowQuests(true); setSidebarOpen(false) }} title="Quest log" />
                <SidebarButton icon="campfire" label="Rest" onClick={() => { handleOpenRest(); setSidebarOpen(false) }} title="Rest" disabled={inCombat} />
                <SidebarButton icon="alert" label="Traps" onClick={() => { setShowTraps(true); setSidebarOpen(false) }} title="Traps & hazards" />
              </SidebarGroup>

              <SidebarGroup label="World">
                <SidebarButton icon="sun" label="Scene" onClick={() => { setShowEnvironment(true); setSidebarOpen(false) }} title="Weather, lighting, terrain" />
                <SidebarButton icon="drop" label="Exhaustion" onClick={() => { setShowExhaustion(true); setSidebarOpen(false) }} title="Exhaustion" badge={(gameState.game_state?.exhaustion ?? 0) > 0 ? `${gameState.game_state.exhaustion}` : undefined} />
                <SidebarButton icon="leaf" label="Survival" onClick={() => { setShowSurvival(true); setSidebarOpen(false) }} title="Food & water" />
                <SidebarButton icon="tent" label="Mounts" onClick={() => { setShowMounts(true); setSidebarOpen(false) }} title="Mounts & vehicles" />
              </SidebarGroup>

              <SidebarGroup label="Social">
                <SidebarButton icon="users" label="Social" onClick={() => { setShowSocial(true); setSidebarOpen(false) }} title="Social interaction" />
                <SidebarButton icon="clock" label="Downtime" onClick={() => { setShowDowntime(true); setSidebarOpen(false) }} title="Downtime" />
              </SidebarGroup>

              <SidebarGroup label="Media">
                <SidebarButton icon="eye" label="Images" onClick={() => { setShowImages(true); setSidebarOpen(false) }} title="Scene images" />
                <SidebarButton icon="chat" label="Voice" onClick={() => { setShowVoice(true); setSidebarOpen(false) }} title="TTS narration" ring={autoNarrate && ttsConfigured} />
                <SidebarButton icon="skull" label="Legendary" onClick={() => { setShowLegendary(true); setSidebarOpen(false) }} title="Legendary actions" />
              </SidebarGroup>

              <SidebarGroup label="System">
                <SidebarButton icon="lock" label="Save / Load" onClick={() => { handleOpenSaves(); setSidebarOpen(false) }} title="Save slots" />
              </SidebarGroup>
            </div>
          </aside>
        </div>
      )}

      {/* Main Content Container */}
      <main className="flex-1 w-full max-w-7xl mx-auto px-3 sm:px-6 py-4 sm:py-5 flex flex-col gap-4 min-h-0">
        {/* Dismissible error banner */}
        {error && (
          <div
            role="alert"
            className="flex items-start justify-between gap-2 rounded border border-secondary/50 bg-blood-900 px-3 py-2 text-sm text-blood-200 animate-slide-up"
          >
            <span className="min-w-0 break-words">{error}</span>
            <button
              onClick={() => setError(null)}
              aria-label="Dismiss error"
              className="shrink-0 text-blood-300 hover:text-on-surface leading-none"
            >
              ✕
            </button>
          </div>
        )}

        {/* TAB: Chronicle */}
        {activeTab === 'chronicle' && (
          <div className="flex flex-col gap-4 flex-1 min-h-0">
            {/* Compact status strip (mobile / tablet) */}
            <div className="flex flex-wrap items-center gap-1.5 sm:gap-2 text-xs lg:hidden" aria-label="Adventure status">
              <div className="flex items-center gap-1.5 bg-surface-lowest border border-outline-variant rounded-full pl-2 pr-2.5 py-1 shrink-0" title="Hit points">
                <Icon name="heart" size={12} className="text-secondary" />
                <div className="w-10 sm:w-14 h-1.5 bg-surface-container-highest rounded-full overflow-hidden">
                  <div
                    className={`h-full ${hpColor((gameState.character.hp / gameState.character.max_hp) * 100)} transition-all duration-500 ease-out`}
                    style={{ width: `${Math.max(0, Math.min(100, (gameState.character.hp / gameState.character.max_hp) * 100))}%` }}
                  />
                </div>
                <span className="font-mono text-on-surface font-semibold tabular-nums">
                  {gameState.character.hp}/{gameState.character.max_hp}
                </span>
              </div>
              <div className="flex items-center gap-1 min-w-0 max-w-[12rem] sm:max-w-xs bg-surface-lowest border border-outline-variant rounded-full px-2.5 py-1 text-on-surface-variant" title={gameState.game_state?.location || 'Unknown'}>
                <span className="shrink-0" aria-hidden="true"><InlineIcon name="map" /></span>
                <span className="truncate">{gameState.game_state?.location || 'Unknown'}</span>
              </div>
              <button
                type="button"
                onClick={() => setActiveTab('quests')}
                className="flex items-center gap-1 bg-surface-lowest hover:bg-surface-low border border-outline-variant rounded-full px-2.5 py-1 text-on-surface-variant transition-colors shrink-0"
                title="Open the quest log"
              >
                <span aria-hidden="true"><InlineIcon name="scroll" /></span>
                {(gameState.game_state?.active_quests?.length ?? 0) > 0
                  ? `${gameState.game_state.active_quests.length} quest${gameState.game_state.active_quests.length === 1 ? '' : 's'}`
                  : 'Quests'}
              </button>
              <span className="bg-surface-variant text-primary border border-outline-variant rounded-full px-2.5 py-1 font-mono font-semibold shrink-0 tabular-nums">Act {gameState.current_act}</span>
              <span className="text-tertiary font-mono font-semibold shrink-0 tabular-nums">✦ {gameState.xp} XP</span>
            </div>

            {/* Top Collapsible Stage: Battlemap during combat, cached Scene Art otherwise */}
            {inCombat && combatState?.encounter ? (
              <BattleMap
                encounter={combatState.encounter}
                currentTurnId={combatState.current_turn_id || null}
                roundNumber={combatState.round || combatState.encounter.round_number || 1}
                isPlayerTurn={isPlayerTurn}
                busy={combatBusy}
                maxAttacks={attacksPerAction(gameState.character.char_class, gameState.character.level)}
                selectedEnemyId={selectedBattleEnemyId}
                onSelectEnemy={setSelectedBattleEnemyId}
                onMove={handleMove}
                onAttack={handleAttack}
                onOpenActions={() => setShowActions(true)}
                onOpenSpells={isSpellcaster ? () => setShowSpells(true) : undefined}
                onNextTurn={handleNextTurn}
                onResolveEnemyTurn={handleResolveEnemyTurn}
              />
            ) : sceneImage ? (
              <section aria-label="Scene illustration" className="rounded border border-outline-variant bg-surface-lowest overflow-hidden">
                <div className="flex items-center justify-between gap-2 px-3 py-1.5 bg-surface-low border-b border-outline-variant">
                  <span className="text-xs font-bold text-on-surface truncate flex items-center gap-1.5">
                    <Icon name="eye" size={14} className="text-primary shrink-0" />
                    {sceneImage.label}
                  </span>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => setShowImages(true)}
                      className="text-xs font-bold text-primary hover:underline"
                    >
                      Image Studio
                    </button>
                    <button
                      type="button"
                      aria-label={sceneCollapsed ? 'Expand scene illustration' : 'Collapse scene illustration'}
                      aria-expanded={!sceneCollapsed}
                      onClick={() => setSceneCollapsed((v) => !v)}
                      className="inline-flex h-6 w-6 items-center justify-center rounded border border-outline-variant bg-surface-lowest text-on-surface-variant hover:text-on-surface"
                    >
                      <Icon name={sceneCollapsed ? 'chevron-down' : 'chevron-up'} size={14} />
                    </button>
                  </div>
                </div>
                {!sceneCollapsed && (
                  <button
                    type="button"
                    onClick={() => setShowImages(true)}
                    className="group relative block w-full h-28 sm:h-40 overflow-hidden text-left"
                    title="Open the Image Studio"
                  >
                    <img
                      src={sceneImage.url}
                      alt={sceneImage.label}
                      loading="lazy"
                      className="w-full h-full object-cover transition-opacity duration-200 group-hover:opacity-95"
                    />
                  </button>
                )}
              </section>
            ) : null}

            {/* Two-Column Chronicle + Hero/Dice Rail */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch flex-1 min-h-0">
              {/* Left: Narrative Chronicle Column */}
              <section aria-label="Adventure Chronicle" className="lg:col-span-8 flex flex-col gap-3 min-w-0 lg:h-full lg:min-h-0">
                <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-outline-variant pb-2">
                  <h2 className="font-headline text-2xl sm:text-3xl font-bold text-on-surface truncate">
                    {gameState.game_state?.location || gameState.world.name}
                  </h2>
                  <span className="font-mono text-xs text-on-surface-variant tabular-nums shrink-0">
                    Act {gameState.current_act} · {gameState.xp} XP
                  </span>
                </div>

                <MessageScroller key={gid} compact={inCombat}>
                  {story.map((entry, i) => (
                    <article
                      key={`${entry.timestamp}-${i}`}
                      className={`animate-fade-in ${
                        entry.role === 'dm'
                          ? 'rounded border border-outline-variant bg-surface-lowest p-4 sm:p-5 text-on-surface'
                          : entry.role === 'system'
                          ? 'border-l-2 border-primary bg-surface-low/60 px-3.5 py-2 rounded-r'
                          : 'rounded border border-outline-variant bg-surface-low px-4 py-3 ml-auto w-fit max-w-[92%]'
                      }`}
                    >
                      <div className={`text-xs mb-1.5 font-bold uppercase tracking-wide flex items-center gap-1.5 ${
                        entry.role === 'dm'
                          ? 'text-primary'
                          : entry.role === 'system'
                          ? 'text-on-surface-variant'
                          : 'text-on-surface-variant'
                      }`}>
                        {entry.role === 'dm' ? <><InlineIcon name="sword" /> Dungeon Master</>
                          : entry.role === 'system' ? <><InlineIcon name="info" /> System</>
                          : <><InlineIcon name="user" /> {gameState.character.name}</>}
                      </div>
                      {entry.role === 'dm' ? (
                        <MarkdownProse
                          content={entry.content}
                          className="text-[15px] sm:text-base leading-7 text-on-surface"
                        />
                      ) : (
                        <div
                          className={`whitespace-pre-wrap break-words ${
                            entry.role === 'system'
                              ? 'font-mono text-xs leading-5 text-on-surface-variant'
                              : 'text-sm sm:text-[15px] leading-6 text-on-surface'
                          }`}
                        >
                          {entry.content}
                        </div>
                      )}
                    </article>
                  ))}

                  {streamingText && (
                    <article className="rounded border border-primary bg-surface-lowest p-4 sm:p-5 text-on-surface">
                      <div className="text-xs text-primary mb-1.5 font-bold uppercase tracking-wide flex items-center gap-1.5">
                        <InlineIcon name="sword" /> Dungeon Master
                        <span className="ml-1 font-mono text-[11px] normal-case text-on-surface-variant animate-pulse">narrating…</span>
                      </div>
                      <MarkdownProse
                        content={streamingText}
                        streaming
                        className="text-[15px] sm:text-base leading-7 text-on-surface"
                      />
                    </article>
                  )}

                  {loading && !streamingText && (
                    <div className="text-on-surface-variant animate-pulse text-center py-4 text-sm font-medium">
                      <InlineIcon name="d20" /> The DM considers your actions...
                    </div>
                  )}

                  {story.length === 0 && !streamingText && !loading && (
                    <div className="text-on-surface-variant text-sm text-center py-6 rounded border border-dashed border-outline-variant bg-surface-low">
                      The page is blank. Describe what you do to begin.
                    </div>
                  )}

                  <SkillCheckResolutionCard
                    resolution={skillCheckResolution}
                    onDismiss={() => setSkillCheckResolution(null)}
                  />

                  {gameEvents.map(({ uid, event }, idx) => {
                    const isCollapsed = collapsedEvents.has(uid)
                      ? true
                      : expandedEvents.has(uid)
                        ? false
                        : shouldCollapse(idx, gameEvents.length, EXPAND_RECENT)
                    return (
                      <GameEventRenderer
                        key={`${event.type}-${uid}`}
                        event={event}
                        gameId={gid}
                        animate
                        collapsed={isCollapsed}
                        onDismiss={() => setGameEvents((prev) => prev.filter((t) => t.uid !== uid))}
                        onCheckResolved={(result) => {
                          const d = result.data
                          const rolls = d.rolls ?? []
                          const mod = d.modifier ?? 0
                          const total = d.total ?? 0
                          const rollPart = rolls.length === 1
                            ? `${rolls[0]} ${mod >= 0 ? '+' : '-'} ${Math.abs(mod)} = ${total}`
                            : String(total)
                          const line = d.dc !== undefined && d.dc !== null
                            ? `🎲 ${result.label}: ${rollPart} vs DC ${d.dc} → ${d.success ? 'Success' : 'Failure'}`
                            : `🎲 ${result.label}: ${rollPart}`
                          addToStory({
                            role: 'system',
                            content: line,
                            timestamp: new Date().toISOString(),
                          })
                        }}
                        onContinueWithCheck={(msg) => void handleAction(msg)}
                        onToggleCollapse={() => {
                          if (isCollapsed) {
                            setCollapsedEvents((s) => { const n = new Set(s); n.delete(uid); return n })
                            setExpandedEvents((s) => new Set(s).add(uid))
                          } else {
                            setExpandedEvents((s) => { const n = new Set(s); n.delete(uid); return n })
                            setCollapsedEvents((s) => new Set(s).add(uid))
                          }
                        }}
                      />
                    )
                  })}
                </MessageScroller>

                {/* Docked Composer (hidden in combat — replaced by BattleMap Action Dock) */}
                {!inCombat && (
                  <form
                    className="panel shrink-0 p-3 sm:p-4 focus-within:border-primary"
                    onSubmit={(e) => { e.preventDefault(); void handleAction() }}
                    aria-label="Take an action"
                  >
                    <label htmlFor="action-input" className="sr-only">What do you do?</label>
                    <div className="flex items-start gap-2">
                      <textarea
                        ref={promptRef}
                        id="action-input"
                        rows={2}
                        className="min-w-0 flex-1 resize-none bg-transparent px-1 py-1 text-sm sm:text-base text-on-surface placeholder:text-on-surface-variant focus:outline-none"
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                            e.preventDefault()
                            e.currentTarget.form?.requestSubmit()
                          }
                        }}
                        value={actionInput}
                        onChange={(e) => setActionInput(e.target.value)}
                        placeholder="What do you do?"
                        disabled={loading}
                        autoComplete="off"
                      />
                      <button
                        type="submit"
                        className="btn-primary px-3.5 sm:px-5 shrink-0 text-sm"
                        disabled={loading || !actionInput.trim()}
                      >
                        <InlineIcon name="send" /> Act
                      </button>
                    </div>
                    <div className="flex gap-1.5 mt-2 flex-wrap items-center">
                      {actionSuggestions.length > 0 && actionSuggestions.slice(0, 6).map((suggestion, idx) => {
                        const selected = actionInput === suggestion
                        return (
                          <button
                            type="button"
                            key={`ai-${idx}`}
                            aria-pressed={selected}
                            onClick={() => { setActionInput(suggestion); promptRef.current?.focus() }}
                            className={`max-w-full truncate rounded-full border px-3 py-1 text-xs font-bold transition-colors duration-state-change hover:border-primary hover:bg-surface-variant hover:text-primary ${
                              selected
                                ? 'border-primary bg-surface-variant text-primary'
                                : 'border-outline-variant bg-surface-low text-on-surface'
                            }`}
                            title={`Suggested action: ${suggestion}`}
                          >
                            <InlineIcon name="sparkles" /> {suggestion}
                          </button>
                        )
                      })}
                      {actionSuggestions.length === 0 && (
                        <>
                          {suggestionsLoading && (
                            <span
                              role="status"
                              className="inline-flex items-center gap-1 rounded-full border border-outline-variant bg-surface-low px-2.5 py-1 text-xs font-mono text-on-surface-variant animate-pulse"
                            >
                              Updating suggestions…
                            </span>
                          )}
                          {['Look around', 'Check inventory', 'Check my stats'].map((q) => (
                            <button
                              type="button"
                              key={q}
                              onClick={() => { setActionInput(q); promptRef.current?.focus() }}
                              className="max-w-full truncate rounded-full border border-outline-variant bg-surface-low px-3 py-1 text-xs font-bold text-on-surface-variant transition-colors duration-state-change hover:border-primary hover:text-primary"
                            >
                              {q}
                            </button>
                          ))}
                        </>
                      )}
                    </div>
                  </form>
                )}
              </section>

              {/* Right: Hero Ledger + Combat Tracker + Quick Dice Tray */}
              <aside aria-label="Hero Ledger and Dice Tray" className="lg:col-span-4 space-y-4 min-w-0 lg:h-full lg:overflow-y-auto lg:pr-1">
                {/* Hero Ledger */}
                <div className="panel p-4">
                  <div className="flex items-start justify-between gap-2 mb-3 border-b border-outline-variant pb-2">
                    <div className="min-w-0">
                      <h2 className="font-headline text-xl font-bold text-on-surface truncate">
                        {gameState.character.name}
                      </h2>
                      <p className="text-xs text-on-surface-variant truncate">
                        Level {gameState.character.level} {gameState.character.race} {gameState.character.char_class}
                        {gameState.character.alignment && ` · ${ALIGNMENT_LABELS[gameState.character.alignment] ?? gameState.character.alignment}`}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => setActiveTab('sheet')}
                      title="Open Character & Gear tab"
                      className="text-xs font-bold text-primary hover:underline shrink-0"
                    >
                      View Sheet →
                    </button>
                  </div>

                  {/* HP Bar */}
                  <div className="mb-3">
                    <div className="flex justify-between text-xs mb-1">
                      <span className="font-bold text-on-surface-variant">Health</span>
                      <span className="font-mono font-semibold text-on-surface tabular-nums">
                        {gameState.character.hp} / {gameState.character.max_hp}
                      </span>
                    </div>
                    <div className="h-2 bg-surface-container-highest rounded-full overflow-hidden">
                      <div
                        className={`h-full ${hpColor((gameState.character.hp / gameState.character.max_hp) * 100)} transition-all duration-500 ease-out`}
                        style={{ width: `${Math.max(0, Math.min(100, (gameState.character.hp / gameState.character.max_hp) * 100))}%` }}
                      />
                    </div>
                  </div>

                  {/* Exhaustion indicator */}
                  {(gameState.game_state?.exhaustion ?? 0) > 0 && (() => {
                    const ex = gameState.game_state?.exhaustion ?? 0
                    const pipTone = ex >= 5 ? 'bg-secondary' : ex >= 3 ? 'bg-warning' : 'bg-primary'
                    return (
                      <button
                        type="button"
                        onClick={() => setShowExhaustion(true)}
                        className="w-full text-left bg-blood-900 border border-secondary/40 rounded px-2.5 py-1.5 mb-2.5 transition-colors hover:border-secondary"
                        title="View exhaustion details & adjust"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-mono text-xs font-semibold text-secondary tabular-nums">Exhaustion {ex}/6</span>
                          <div className="flex gap-0.5">
                            {[1, 2, 3, 4, 5, 6].map((n) => (
                              <span
                                key={n}
                                className={`w-1.5 h-3 rounded-sm ${ex >= n ? pipTone : 'bg-surface-container-highest'}`}
                              />
                            ))}
                          </div>
                        </div>
                      </button>
                    )
                  })()}

                  {/* Survival indicator */}
                  {(() => {
                    const sv = gameState.game_state?.survival
                    const foodDays = sv?.days_without_food ?? 0
                    const waterDays = sv?.days_without_water ?? 0
                    if (foodDays <= 0 && waterDays <= 0) return null
                    return (
                      <button
                        type="button"
                        onClick={() => setShowSurvival(true)}
                        className="w-full text-left rounded px-2.5 py-1.5 mb-2.5 border border-warning/40 bg-surface-low text-xs font-mono font-semibold text-warning hover:border-warning transition-colors"
                      >
                        Survival: {foodDays > 0 && `Food ${foodDays}d`}{foodDays > 0 && waterDays > 0 && ' · '}{waterDays > 0 && `Water ${waterDays}d`}
                      </button>
                    )
                  })()}

                  {/* Stat Grid */}
                  <div className="grid grid-cols-3 gap-2 mb-3 text-center">
                    <div className="rounded border border-outline-variant bg-surface-low py-1.5 px-2">
                      <div className="text-[10px] font-bold uppercase text-on-surface-variant">AC</div>
                      <div className="font-mono text-sm font-semibold text-on-surface tabular-nums">
                        {equipmentStats?.armor_class ?? gameState.character.armor_class ?? '—'}
                      </div>
                    </div>
                    <div className="rounded border border-outline-variant bg-surface-low py-1.5 px-2">
                      <div className="text-[10px] font-bold uppercase text-on-surface-variant">Act</div>
                      <div className="font-mono text-sm font-semibold text-primary tabular-nums">{gameState.current_act}</div>
                    </div>
                    <div className="rounded border border-outline-variant bg-surface-low py-1.5 px-2">
                      <div className="text-[10px] font-bold uppercase text-on-surface-variant">XP</div>
                      <div className="font-mono text-sm font-semibold text-tertiary tabular-nums">{gameState.xp}</div>
                    </div>
                  </div>

                  {/* Location & Quests */}
                  <div className="flex flex-wrap items-center gap-1.5 text-xs">
                    <span className="inline-flex items-center gap-1 min-w-0 max-w-full bg-surface-low border border-outline-variant rounded px-2 py-1 text-on-surface-variant" title={gameState.game_state?.location || 'Unknown'}>
                      <InlineIcon name="map" />
                      <span className="truncate">{gameState.game_state?.location || 'Unknown'}</span>
                    </span>
                    <button
                      type="button"
                      onClick={() => setActiveTab('quests')}
                      className="inline-flex items-center gap-1 bg-surface-low hover:bg-surface-variant border border-outline-variant rounded px-2 py-1 text-xs font-bold text-on-surface transition-colors"
                    >
                      <InlineIcon name="scroll" />
                      {gameState.game_state?.active_quests?.length ?? 0} active
                    </button>
                  </div>

                  {/* Feats & ASI indicator */}
                  {featStatus && (
                    <button
                      type="button"
                      onClick={() => setShowFeats(true)}
                      className="w-full flex items-center justify-between mt-2.5 bg-surface-low hover:bg-surface-variant border border-outline-variant rounded px-2.5 py-1.5 text-xs transition-colors"
                    >
                      <span className="font-bold text-on-surface tabular-nums">
                        {featStatus.feats.length} feat{featStatus.feats.length === 1 ? '' : 's'}
                      </span>
                      {featStatus.asi_available > 0 ? (
                        <span className="font-mono font-semibold text-primary">
                          ✦ {featStatus.asi_available} ASI ready
                        </span>
                      ) : (
                        <span className="font-mono text-on-surface-variant">
                          {featStatus.next_asi_level ? `Next ASI Lv ${featStatus.next_asi_level}` : 'Max ASIs'}
                        </span>
                      )}
                    </button>
                  )}

                  {/* Quick Weapon Summary */}
                  {equipmentStats && visibleAttacks(equipmentStats.attacks).length > 0 && (
                    <div className="mt-3 pt-2.5 border-t border-outline-variant space-y-1">
                      <span className="text-[10px] font-bold uppercase tracking-wide text-on-surface-variant">Attacks</span>
                      {visibleAttacks(equipmentStats.attacks).map((atk, i) => (
                        <div key={i} className="flex justify-between text-xs text-on-surface">
                          <span className="flex items-center gap-1">
                            <Icon name={atk.ranged ? 'bow' : 'sword'} size={12} className="text-secondary" />
                            {atk.name}
                          </span>
                          <span className="font-mono font-semibold tabular-nums text-on-surface-variant">
                            +{atk.attack_bonus} · {atk.damage_dice_count > 0 ? formatAttackDamage(atk) : `${formatAttackDamage(atk)} dmg`}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* Combat Tracker */}
                {inCombat && combatState?.encounter && (
                  <Suspense fallback={<PanelLoader />}>
                    <CombatTracker
                      combatants={combatState.encounter.combatants}
                      currentTurnId={combatState.current_turn_id || null}
                      roundNumber={combatState.round || 1}
                      isPlayerTurn={isPlayerTurn}
                      onAttack={handleAttack}
                      onNextTurn={handleNextTurn}
                    />
                  </Suspense>
                )}

                {/* Quick Dice Tray */}
                <DiceTray
                  onLogRoll={(text) => {
                    addToStory({
                      role: 'system',
                      content: text,
                      timestamp: new Date().toISOString(),
                    })
                  }}
                />
              </aside>
            </div>
          </div>
        )}

        {/* TAB: Character & Gear */}
        {activeTab === 'sheet' && (
          <CharacterSheetWorkspace
            characterId={gameState.character.id}
            fallbackName={gameState.character.name}
            fallbackRace={gameState.character.race}
            fallbackClass={gameState.character.char_class}
            fallbackLevel={gameState.character.level}
            fallbackHp={gameState.character.hp}
            fallbackMaxHp={gameState.character.max_hp}
            fallbackBackground={gameState.character.background}
            fallbackAlignment={gameState.character.alignment}
            conditions={gameState.game_state?.conditions ?? []}
            equipmentStats={equipmentStats}
            onHpOrGearChange={async () => {
              const state = await getGameState(gameState.game_id)
              setGameState(state)
              await refreshEquipmentStats()
            }}
            onOpenPanel={(panel) => {
              if (panel === 'spells') setShowSpells(true)
              else if (panel === 'feats') setShowFeats(true)
              else if (panel === 'subclass') setShowSubclass(true)
              else if (panel === 'background') setShowBackground(true)
              else if (panel === 'alignment') setShowAlignment(true)
              else if (panel === 'languages') setShowLanguages(true)
            }}
          />
        )}

        {/* TAB: Quests */}
        {activeTab === 'quests' && (
          <QuestLogWorkspace
            gameId={gameState.game_id}
            currentAct={gameState.current_act}
            location={gameState.game_state?.location ?? ''}
            visitedLocations={gameState.game_state?.visited_locations ?? []}
            conditions={gameState.game_state?.conditions ?? []}
            onNarration={(entry) => addToStory(entry)}
            onAskRecap={() => {
              setActiveTab('chronicle')
              void handleAction('Give me a brief recap of our current quests, key NPCs, and recent events.')
            }}
          />
        )}
      </main>

      {/* Mobile Bottom Navigation */}
      <nav
        aria-label="Mobile navigation"
        className="md:hidden fixed bottom-0 inset-x-0 z-30 border-t border-outline-variant bg-surface-lowest grid grid-cols-4"
      >
        {([
          { id: 'chronicle', label: 'Chronicle', icon: 'sword' as IconName },
          { id: 'sheet', label: 'Sheet', icon: 'user' as IconName },
          { id: 'quests', label: 'Quests', icon: 'book' as IconName },
        ] as const).map((item) => {
          const active = activeTab === item.id
          return (
            <button
              key={item.id}
              type="button"
              aria-current={active ? 'page' : undefined}
              onClick={() => setActiveTab(item.id)}
              className={`flex flex-col items-center justify-center gap-0.5 py-2 text-[11px] font-bold transition-colors ${
                active ? 'text-primary bg-surface-variant/60' : 'text-on-surface-variant'
              }`}
            >
              <Icon name={item.icon} size={18} />
              {item.label}
            </button>
          )
        })}
        <button
          type="button"
          onClick={() => setSidebarOpen(true)}
          className="flex flex-col items-center justify-center gap-0.5 py-2 text-[11px] font-bold text-on-surface-variant"
        >
          <Icon name="layers" size={18} />
          Tools
        </button>
      </nav>

      {/* World Map overlay */}
      {showMap && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => !mapLoading && setShowMap(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-2xl w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-3">
              <h2 className="font-fantasy text-2xl text-parchment-200">🗺️ World Map</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowMap(false)}
                disabled={mapLoading}
              >
                ×
              </button>
            </div>
            {mapLoading && !worldMap ? (
              <div className="text-parchment-400 animate-pulse text-center py-12">Charting the realm…</div>
            ) : worldMap ? (
              <Suspense fallback={<PanelLoader />}>
                <WorldMap map={worldMap} traveling={mapLoading} onTravel={handleTravel} />
              </Suspense>
            ) : (
              <div className="text-parchment-500 text-center py-8">No map data available.</div>
            )}
            <p className="text-xs text-parchment-600 mt-3 text-center">
              Click a glowing region to travel. Random encounters may occur en route.
            </p>
          </div>
        </div>
      )}

      {/* Save / Load overlay */}
      {showSaves && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => !saveBusy && setShowSaves(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-lg w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200">💾 Save & Load</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowSaves(false)}
                disabled={saveBusy}
              >
                ×
              </button>
            </div>

            {/* Create new save */}
            <div className="flex gap-2 mb-4">
              <input
                className="input-field flex-1 min-w-0"
                value={newSaveName}
                onChange={(e) => setNewSaveName(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && handleCreateSave()}
                placeholder="Save name (e.g., 'Before the dragon')"
                disabled={saveBusy}
              />
              <button
                className="btn-primary px-4"
                onClick={handleCreateSave}
                disabled={saveBusy}
              >
                Save
              </button>
            </div>

            {/* Existing saves */}
            {saveSlots.length === 0 ? (
              <div className="text-parchment-500 text-center py-8">No saves yet. Create one above.</div>
            ) : (
              <div className="space-y-2">
                {saveSlots.map((slot) => (
                  <div
                    key={slot.id}
                    className="flex items-center justify-between bg-parchment-900/60 rounded-lg p-3"
                  >
                    <div className="min-w-0">
                      <div className="text-parchment-200 font-semibold truncate">{slot.slot_name}</div>
                      <div className="text-xs text-parchment-500">
                        {slot.created_at ? new Date(slot.created_at).toLocaleString() : ''} · Lv {slot.character_level ?? '?'} · {slot.character_hp ?? '?'}/{slot.character_max_hp ?? '?'} HP · Act {slot.current_act}
                      </div>
                    </div>
                    <div className="flex gap-2 shrink-0 ml-2">
                      <button
                        className="text-xs bg-arcane-700 hover:bg-arcane-600 text-parchment-200 px-3 py-1 rounded transition-colors disabled:opacity-50"
                        onClick={() => handleLoadSave(slot.id)}
                        disabled={saveBusy}
                      >
                        Load
                      </button>
                      <button
                        className="text-xs bg-blood-800 hover:bg-blood-700 text-parchment-200 px-2 py-1 rounded transition-colors disabled:opacity-50"
                        onClick={() => handleDeleteSave(slot.id)}
                        disabled={saveBusy}
                      >
                        🗑
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
            <p className="text-xs text-parchment-600 mt-3 text-center">
              Loading a save rewinds your character, inventory, and story to that moment.
            </p>
          </div>
        </div>
      )}

      {/* Rest overlay */}
      {showRest && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => !restBusy && setShowRest(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-md w-full animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200">💤 Rest</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowRest(false)}
                disabled={restBusy}
              >
                ×
              </button>
            </div>

            {restInfo ? (
              <>
                <div className="bg-parchment-900/60 rounded-lg p-3 mb-4 space-y-1 text-sm">
                  <div className="flex justify-between">
                    <span className="text-parchment-500">Health</span>
                    <span className="text-parchment-200">{restInfo.current_hp} / {restInfo.max_hp} HP</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-parchment-500">Hit Dice</span>
                    <span className="text-parchment-200">
                      {restInfo.hit_dice_available} / {restInfo.hit_dice_total} × d{restInfo.hit_die_size}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-parchment-500">CON modifier</span>
                    <span className="text-parchment-200">{restInfo.constitution_modifier >= 0 ? '+' : ''}{restInfo.constitution_modifier}</span>
                  </div>
                  {restInfo.is_caster && (
                    <div className="flex justify-between">
                      <span className="text-parchment-500">Spellcaster</span>
                      <span className="text-arcane-300">Slots recover on long rest</span>
                    </div>
                  )}
                </div>

                {restResult && (
                  <div className="bg-arcane-900/40 border border-arcane-700 rounded-lg p-3 mb-4 text-sm text-parchment-200">
                    {restResult}
                  </div>
                )}

                <div className="flex flex-col gap-2">
                  <button
                    className="btn-primary w-full"
                    onClick={handleShortRest}
                    disabled={restBusy || restInfo.hit_dice_available <= 0 || restInfo.current_hp >= restInfo.max_hp}
                    title="Spend Hit Dice to heal (≥1 hour)"
                  >
                    🔥 Short Rest
                  </button>
                  <button
                    className="btn-primary w-full bg-arcane-700 hover:bg-arcane-600"
                    onClick={handleLongRest}
                    disabled={restBusy}
                    title="Full HP, recover Hit Dice + spell slots, clear conditions (≥8 hours)"
                  >
                    🌙 Long Rest
                  </button>
                </div>
                <p className="text-xs text-parchment-600 mt-3 text-center">
                  A short rest spends Hit Dice to heal. A long rest restores full HP and recovers half your Hit Dice.
                </p>
              </>
            ) : (
              <div className="text-parchment-400 animate-pulse text-center py-8">Gathering your strength…</div>
            )}
          </div>
        </div>
      )}

      {/* Skills overlay */}
      {showSkills && gameState?.character?.id && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => setShowSkills(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-lg w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200"><InlineIcon name="scroll" /> Skills</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowSkills(false)}
              >
                ×
              </button>
            </div>
            <Suspense fallback={<PanelLoader />}>
              <SkillsPanel characterId={gameState.character.id} />
            </Suspense>
          </div>
        </div>
      )}

      {/* Saving Throws overlay */}
      {showSavingThrows && gameState?.character?.id && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => setShowSavingThrows(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-lg w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200">🛡️ Saving Throws</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowSavingThrows(false)}
              >
                ×
              </button>
            </div>
            <Suspense fallback={<PanelLoader />}>
              <SavingThrowsPanel
                characterId={gameState.character.id}
                conditions={gameState.game_state.conditions}
              />
            </Suspense>
          </div>
        </div>
      )}

      {/* Background / Origin overlay */}
      {showBackground && gameState?.character?.id && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => {
            setShowBackground(false)
            refreshEquipmentStats()
          }}
        >
          <div
            className="panel max-w-lg w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200">🎭 Origin</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => {
                  setShowBackground(false)
                  refreshEquipmentStats()
                }}
              >
                ×
              </button>
            </div>
            <Suspense fallback={<PanelLoader />}>
              <BackgroundPanel
                characterId={gameState.character.id}
                onChanged={async () => {
                  // Equipment/gold/HP may have changed; refresh game state.
                  const state = await getGameState(gameState.game_id)
                  setGameState(state)
                }}
              />
            </Suspense>
          </div>
        </div>
      )}

      {/* Alignment overlay */}
      {showAlignment && gameState?.character?.id && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => setShowAlignment(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-lg w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200">⚖️ Alignment</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowAlignment(false)}
              >
                ×
              </button>
            </div>
            <Suspense fallback={<PanelLoader />}>
              <AlignmentPanel
                characterId={gameState.character.id}
                onChanged={async () => {
                  // The sidebar alignment label + DM context depend on this.
                  const state = await getGameState(gameState.game_id)
                  setGameState(state)
                }}
              />
            </Suspense>
          </div>
        </div>
      )}

      {/* Languages overlay */}
      {showLanguages && gameState?.character?.id && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => setShowLanguages(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-lg w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200">🗣️ Languages</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowLanguages(false)}
              >
                ×
              </button>
            </div>
            <Suspense fallback={<PanelLoader />}>
              <LanguagesPanel
                characterId={gameState.character.id}
                onChanged={async () => {
                  // Languages shape DM narration & comprehension checks.
                  const state = await getGameState(gameState.game_id)
                  setGameState(state)
                }}
              />
            </Suspense>
          </div>
        </div>
      )}

      {/* Environment overlay */}
      {showEnvironment && gameState?.game_id && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => setShowEnvironment(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-lg w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200">🌤️ Scene &amp; Weather</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowEnvironment(false)}
              >
                ×
              </button>
            </div>
            <Suspense fallback={<PanelLoader />}>
              <EnvironmentPanel
                gameId={gameState.game_id}
                onChanged={async () => {
                  // The scene drives combat modifiers; refresh game state.
                  const state = await getGameState(gameState.game_id)
                  setGameState(state)
                }}
              />
            </Suspense>
          </div>
        </div>
      )}

      {/* Shop overlay */}
      {showShop && gameState?.game_id && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => setShowShop(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-lg w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200">🛍️ Market</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowShop(false)}
              >
                ×
              </button>
            </div>
            <Suspense fallback={<PanelLoader />}>
              <ShopPanel gameId={gameState.game_id} />
            </Suspense>
          </div>
        </div>
      )}

      {/* Inventory overlay */}
      {showInventory && gameState?.character?.id && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => {
            setShowInventory(false)
            refreshEquipmentStats()
          }}
        >
          <div
            className="panel max-w-lg w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200">🎒 Inventory</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => {
                  setShowInventory(false)
                  refreshEquipmentStats()
                }}
              >
                ×
              </button>
            </div>
            <Suspense fallback={<PanelLoader />}>
              <InventoryPanel
                characterId={gameState.character.id}
                onHpChange={async () => {
                  // Potion use changed HP; refresh game state.
                  const state = await getGameState(gameState.game_id)
                  setGameState(state)
                }}
              />
            </Suspense>
          </div>
        </div>
      )}

      {showSpells && gameState?.character?.id && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => setShowSpells(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-2xl w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200">🔮 Spellbook</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowSpells(false)}
              >
                ×
              </button>
            </div>
            <Suspense fallback={<PanelLoader />}>
              <SpellsPanel
                characterId={gameState.character.id}
                activeConditions={gameState.game_state.conditions}
                combatContext={
                  inCombat && combatState?.encounter
                    ? {
                        gameId: gid,
                        enemies: combatState.encounter.combatants.filter((c) => c.side === 'enemy'),
                        defaultTargetId: selectedBattleEnemyId,
                        spentActions:
                          combatState.encounter.combatants.find((c) => c.id === 'player')?.spent_actions ?? [],
                        onCombatCast: (res) => {
                          addToStory({
                            role: 'system',
                            content: res.result.story_entry,
                            timestamp: new Date().toISOString(),
                          })
                          syncCombatFromEncounter(res.encounter, res.combat_active, res.winner)
                          if (!res.combat_active && res.winner) {
                            addToStory({
                              role: 'system',
                              content:
                                res.winner === 'player'
                                  ? 'Victory! You have defeated all enemies!'
                                  : 'You have been defeated...',
                              timestamp: new Date().toISOString(),
                            })
                          }
                        },
                      }
                    : undefined
                }
                onChanged={async () => {
                  // Casting consumes slots / heals / damages — refresh game state.
                  const state = await getGameState(gameState.game_id)
                  setGameState(state)
                }}
              />
            </Suspense>
          </div>
        </div>
      )}

      {showFeats && gameState?.character?.id && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => setShowFeats(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-2xl w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200">🏆 Feats &amp; Abilities</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowFeats(false)}
              >
                ×
              </button>
            </div>
            <Suspense fallback={<PanelLoader />}>
              <FeatsPanel
                characterId={gameState.character.id}
                onChanged={async () => {
                  // Learning a feat can change ability scores / HP (Tough), which
                  // reshapes AC (Dex/Con) and max HP — refresh state, gear & the
                  // sidebar feat/ASI indicator.
                  const state = await getGameState(gameState.game_id)
                  setGameState(state)
                  await refreshEquipmentStats()
                  await refreshFeatStatus()
                }}
              />
            </Suspense>
          </div>
        </div>
      )}

      {/* Subclass overlay */}
      {showSubclass && gameState?.character?.id && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => setShowSubclass(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-2xl w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200">⚔️ Subclass &amp; Features</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowSubclass(false)}
              >
                ×
              </button>
            </div>
            <Suspense fallback={<PanelLoader />}>
              <SubclassPanel
                characterId={gameState.character.id}
                onChanged={async () => {
                  const state = await getGameState(gameState.game_id)
                  setGameState(state)
                }}
              />
            </Suspense>
          </div>
        </div>
      )}

      {/* Exhaustion overlay */}
      {showExhaustion && gameState?.game_id && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => setShowExhaustion(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-lg w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200">🥵 Exhaustion</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowExhaustion(false)}
              >
                ×
              </button>
            </div>
            <Suspense fallback={<PanelLoader />}>
              <ExhaustionPanel
                gameId={gameState.game_id}
                onNarration={(entry) => addToStory(entry)}
                onChanged={async () => {
                  // Changing exhaustion alters the game_state (exhaustion level),
                  // and level 6 drops HP to 0 — refresh state so the sidebar
                  // indicator + HP bar stay in sync.
                  const state = await getGameState(gameState.game_id)
                  setGameState(state)
                }}
              />
            </Suspense>
          </div>
        </div>
      )}

      {/* Survival overlay */}
      {showSurvival && gameState?.game_id && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => setShowSurvival(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-lg w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200">🍖 Survival</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowSurvival(false)}
              >
                ×
              </button>
            </div>
            <Suspense fallback={<PanelLoader />}>
              <SurvivalPanel
                gameId={gameState.game_id}
                onNarration={(entry) => addToStory(entry)}
                onChanged={async () => {
                  // A survival day can add exhaustion (and at level 6 drop HP
                  // to 0) — refresh state so the sidebar indicator + HP bar
                  // stay in sync.
                  const state = await getGameState(gameState.game_id)
                  setGameState(state)
                }}
              />
            </Suspense>
          </div>
        </div>
      )}

      {/* Traps overlay */}
      {showTraps && gameState?.game_id && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => setShowTraps(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-lg w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200">🪤 Traps & Hazards</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowTraps(false)}
              >
                ×
              </button>
            </div>
            <Suspense fallback={<PanelLoader />}>
              <TrapsPanel
                gameId={gameState.game_id}
                inCombat={inCombat}
                onNarration={(entry) => addToStory(entry)}
                onChanged={async () => {
                  // A trap can deal damage or apply conditions — refresh state
                  // so the sidebar / HP bar stay in sync.
                  const state = await getGameState(gameState.game_id)
                  setGameState(state)
                }}
              />
            </Suspense>
          </div>
        </div>
      )}

      {/* Social Interaction overlay */}
      {showSocial && gameState?.game_id && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => setShowSocial(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-lg w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200">💬 Social Interaction</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowSocial(false)}
              >
                ×
              </button>
            </div>
            <Suspense fallback={<PanelLoader />}>
              <SocialPanel
                gameId={gameState.game_id}
                onNarration={(entry) => addToStory(entry)}
                onChanged={async () => {
                  const state = await getGameState(gameState.game_id)
                  setGameState(state)
                }}
              />
            </Suspense>
          </div>
        </div>
      )}

      {/* Downtime overlay */}
      {showDowntime && gameState?.game_id && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => setShowDowntime(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-lg w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200">⏳ Downtime</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowDowntime(false)}
              >
                ×
              </button>
            </div>
            <Suspense fallback={<PanelLoader />}>
              <DowntimePanel
                gameId={gameState.game_id}
                gold={gameState.character?.gold ?? 0}
                onNarration={(entry) => addToStory(entry)}
                onChanged={async () => {
                  const state = await getGameState(gameState.game_id)
                  setGameState(state)
                }}
              />
            </Suspense>
          </div>
        </div>
      )}

      {/* Mounts overlay */}
      {showMounts && gameState?.game_id && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => setShowMounts(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-lg w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200">🐎 Mounts &amp; Vehicles</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowMounts(false)}
              >
                ×
              </button>
            </div>
            <Suspense fallback={<PanelLoader />}>
              <MountsPanel
                gameId={gameState.game_id}
                characterGold={gameState.character?.gold}
                onNarration={(entry) => addToStory(entry)}
                onChanged={async () => {
                  // Acquiring a mount with payment deducts gold; damage/dismount
                  // can affect HP — refresh the game state to keep things in sync.
                  const state = await getGameState(gameState.game_id)
                  setGameState(state)
                }}
              />
            </Suspense>
          </div>
        </div>
      )}

      {/* Images overlay */}
      {showImages && gameState?.game_id && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => setShowImages(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-lg w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200">🖼️ Image Studio</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowImages(false)}
              >
                ×
              </button>
            </div>
            <Suspense fallback={<PanelLoader />}>
              <ImagePanel
                gameId={gameState.game_id}
                onNarration={(entry) => addToStory(entry)}
                onChanged={async () => {
                  const state = await getGameState(gameState.game_id)
                  setGameState(state)
                  // New artwork may have been cached; refresh the story banner.
                  await refreshSceneArtwork()
                }}
              />
            </Suspense>
          </div>
        </div>
      )}

      {/* Voice narration overlay */}
      {showVoice && gameState?.game_id && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => setShowVoice(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-lg w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200">🔊 Voice Narration</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowVoice(false)}
              >
                ×
              </button>
            </div>
            <Suspense fallback={<PanelLoader />}>
              <VoicePanel
                gameId={gameState.game_id}
                onNarration={(entry) => addToStory(entry)}
                onChanged={async () => {
                  const state = await getGameState(gameState.game_id)
                  setGameState(state)
                }}
              />
            </Suspense>
          </div>
        </div>
      )}

      {/* Legendary actions & lair actions overlay */}
      {showLegendary && gameState?.game_id && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => setShowLegendary(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-lg w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200">🐉 Legendary &amp; Lair Actions</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowLegendary(false)}
              >
                ×
              </button>
            </div>
            <Suspense fallback={<PanelLoader />}>
              <LegendaryPanel
                gameId={gameState.game_id}
                onNarration={(entry) => addToStory(entry)}
                onChanged={async () => {
                  // Legendary/lair attacks can damage the player; refresh state.
                  const state = await getGameState(gameState.game_id)
                  setGameState(state)
                }}
              />
            </Suspense>
          </div>
        </div>
      )}

      {/* Quest log overlay */}
      {showQuests && gameState?.game_id && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 animate-overlay-in"
          onClick={() => setShowQuests(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            className="panel max-w-lg w-full max-h-[90vh] overflow-y-auto animate-scale-in"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-fantasy text-2xl text-parchment-200"><InlineIcon name="scroll" /> Quest Log</h2>
              <button
                className="text-parchment-400 hover:text-parchment-200 text-2xl leading-none"
                aria-label="Close"
                onClick={() => setShowQuests(false)}
              >
                ×
              </button>
            </div>
            <Suspense fallback={<PanelLoader />}>
              <QuestLogPanel
                gameId={gameState.game_id}
                onNarration={(entry) => addToStory(entry)}
              />
            </Suspense>
          </div>
        </div>
      )}

      {showActions && combatState?.encounter && (() => {
        const player = combatState.encounter.combatants.find((c) => c.id === 'player')
        const enemies = combatState.encounter.combatants.filter((c) => c.side === 'enemy')
        if (!player) return null
        return (
          <Suspense fallback={<PanelLoader />}>
            <CombatActionsPanel
              gameId={gid}
              player={player}
              enemies={enemies}
              onResult={handleCombatAction}
              onClose={() => setShowActions(false)}
            />
          </Suspense>
        )
      })()}
    </div>
  )
}