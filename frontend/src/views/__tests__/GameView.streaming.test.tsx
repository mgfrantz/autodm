import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { MemoryRouter, Routes, Route } from 'react-router-dom'

import type { GameEvent, TurnUpdates } from '../../types'

const state = {
  game_id: 1,
  name: 'Test Game',
  character: { id: 1, name: 'Aria', race: 'Elf', char_class: 'Wizard', level: 1, hp: 10, max_hp: 10 },
  world: { id: 1, name: 'Test World' },
  game_state: { location: 'Inn', visited_locations: [], active_quests: [], conditions: [], in_combat: false },
  story_log: [{ role: 'dm', content: 'Opening scene.', timestamp: '2026-01-01T00:00:00Z' }],
  current_act: 1,
  xp: 0,
}

vi.mock('../../stores/api', () => ({
  getGameState: vi.fn(),
  fetchTurnUpdates: vi.fn(),
  streamStartAdventure: vi.fn(),
  streamPlayerAction: vi.fn(),
  getGameImages: vi.fn().mockResolvedValue({ images: [], count: 0, configured: false }),
  getCombatState: vi.fn(),
  makeAttack: vi.fn(),
  moveCombatant: vi.fn(),
  resolveEnemyTurn: vi.fn(),
  nextTurn: vi.fn(),
  getCharacter: vi.fn(),
  getSkills: vi.fn(),
  getSavingThrowProficiencies: vi.fn(),
  listQuests: vi.fn(),
  getWorldMap: vi.fn(),
  travelToRegion: vi.fn(),
  createSaveSlot: vi.fn(),
  listSaveSlots: vi.fn(),
  loadSaveSlot: vi.fn(),
  deleteSaveSlot: vi.fn(),
  getRestInfo: vi.fn(),
  shortRest: vi.fn(),
  longRest: vi.fn(),
  getEquipmentCombatStats: vi.fn().mockResolvedValue(null),
  getCharacterFeats: vi.fn().mockResolvedValue({ feats: [], asi_available: 0, next_asi_level: null }),
  getTTSStatus: vi.fn().mockResolvedValue({ configured: false }),
  narrateLatest: vi.fn(),
  cachedAudioUrl: vi.fn(),
}))
import GameView from '../GameView'
import { useGameStore } from '../../stores/gameStore'
import { fetchTurnUpdates, getGameState, getCombatState, streamPlayerAction } from '../../stores/api'

const diceEvent: GameEvent = {
  type: 'dice_roll',
  label: 'Perception Check',
  data: { rolls: [15], modifier: 3, total: 18 },
  timestamp: '',
}

function renderView() {
  return render(
    <MemoryRouter initialEntries={['/game/1']}>
      <Routes>
        <Route path="/game/:gameId" element={<GameView />} />
      </Routes>
    </MemoryRouter>,
  )
}

async function submitAction() {
  const input = await screen.findByPlaceholderText(/What do you do/)
  fireEvent.change(input, { target: { value: 'Look around' } })
  fireEvent.click(screen.getByRole('button', { name: 'Act' }))
}

beforeEach(() => {
  vi.clearAllMocks()
  HTMLElement.prototype.scrollIntoView = vi.fn()
  useGameStore.setState({ story: [], gameState: null, combatState: null, loading: false, error: null })
  vi.mocked(getGameState).mockResolvedValue(state as never)
  vi.mocked(getCombatState).mockResolvedValue(null as never)
  vi.mocked(streamPlayerAction).mockReset()
})

describe('GameView streamed turns', () => {
  it('commits once on done, dedupes incremental + done game_events, skips extra combat fetch', async () => {
    vi.mocked(streamPlayerAction).mockImplementation(async (_gid, _action, onChunk, onDone, onGameEvent) => {
      onChunk('You see ')
      onChunk('goblins.')
      onGameEvent?.(diceEvent)
      await onDone(false, ['Advance'], undefined, [diceEvent])
    })

    renderView()
    await submitAction()

    await waitFor(() => {
      expect(screen.getByText('You see goblins.')).toBeInTheDocument()
    })
    expect(screen.getAllByText('Perception Check')).toHaveLength(1)
    // Initial load only: combatActive=false means onDone does not fetch and
    // there is no unconditional post-stream refresh.
    expect(getCombatState).toHaveBeenCalledTimes(1)
    expect(useGameStore.getState().story.map((e) => e.content)).toEqual([
      'Opening scene.',
      'Look around',
      'You see goblins.',
    ])
  })

  it('on stream error clears partial text, rolls back the optimistic entry via resync, and shows an error', async () => {
    vi.mocked(streamPlayerAction).mockImplementation(async (_gid, _action, onChunk) => {
      onChunk('partial ')
      throw new Error('Streaming error')
    })

    renderView()
    await submitAction()

    await waitFor(() => {
      expect(screen.getByText(/The DM falters/)).toBeInTheDocument()
    })
    expect(screen.queryByText(/partial/)).not.toBeInTheDocument()
    expect(useGameStore.getState().story.map((e) => e.content)).toEqual(['Opening scene.'])
    expect(getGameState).toHaveBeenCalledTimes(2) // load + error resync
  })

  it('aborts a pending turn on unmount and releases the loading state', async () => {
    vi.mocked(streamPlayerAction).mockImplementation(async (_, __, ___, ____, _____, signal) => {
      await new Promise<void>((resolve) => signal?.addEventListener('abort', () => resolve()))
    })
    const view = renderView()
    await submitAction()
    expect(useGameStore.getState().loading).toBe(true)
    const signal = vi.mocked(streamPlayerAction).mock.calls[0][5]
    view.unmount()
    expect(signal?.aborted).toBe(true)
    expect(useGameStore.getState().loading).toBe(false)
  })

  it('recovers a committed turn after a lost done even if combat refresh fails', async () => {
    vi.mocked(streamPlayerAction).mockImplementation(async () => {
      vi.mocked(getCombatState).mockRejectedValueOnce(new Error('Unavailable'))
      vi.mocked(getGameState).mockResolvedValueOnce({
        ...state,
        story_log: [...state.story_log,
          { role: 'player', content: 'Look around' },
          { role: 'dm', content: 'Saved response' }],
      } as never)
      throw new Error('Connection lost')
    })
    renderView()
    await submitAction()
    await screen.findByText('Saved response')
    expect(useGameStore.getState().story).toHaveLength(3)
  })
})

it('unlocks actions and applies HP before suggestions are ready', async () => {
  let finish!: (updates: TurnUpdates) => void
  vi.mocked(fetchTurnUpdates).mockReturnValueOnce(new Promise((resolve) => { finish = resolve }))
  vi.mocked(streamPlayerAction).mockImplementation(async (gid, action, chunk, done) => {
    chunk('A trap springs.')
    await done(false, [], undefined, [], {
      id: 'spring', game_id: gid, current_act: 1, character: { hp: 7 },
      game_state: state.game_state, combat: { in_combat: false },
      entries: [
        { role: 'player', content: action, timestamp: 'now' },
        { role: 'dm', content: 'A trap springs.', timestamp: 'now' },
      ],
    })
  })
  renderView()
  await submitAction()
  await waitFor(() => expect(useGameStore.getState().loading).toBe(false))
  expect(useGameStore.getState().gameState?.character.hp).toBe(7)
  expect(useGameStore.getState().story).toHaveLength(3)
  expect(getCombatState).toHaveBeenCalledTimes(1)
  finish({ turn_id: 'spring', current_act: 2, updates: {}, action_suggestions: ['Disarm trap'] })
  await screen.findByText(/Disarm trap/)
  expect(useGameStore.getState().gameState?.current_act).toBe(2)
})
