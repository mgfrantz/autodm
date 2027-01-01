import { describe, it, expect, vi, beforeEach, beforeAll } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'

import GameView from '../GameView'
import {
  getGameState,
  streamPlayerAction,
  getCombatState,
  getEquipmentCombatStats,
  getCharacterFeats,
  getTTSStatus,
  narrateLatest,
  getGameImages,
  getCharacter,
  getSkills,
  getSavingThrowProficiencies,
  listQuests,
} from '../../stores/api'
import { useGameStore } from '../../stores/gameStore'
import type { Combatant, CombatState, GameState } from '../../types'

/* ------------------------------------------------------------------ *
 * GameView integration tests.
 *
 * Covers the phase-5 UI behaviours: resilient loading (retry + return
 * home), the always-visible Sheets label, the compact status strip
 * (HP · location · quests · act · XP), a labelled composer that can
 * submit actions, cached scene artwork (never generated on load), and
 * the distinct combat initiative / actions strip.
 * ------------------------------------------------------------------ */

vi.mock('../../stores/api', () => ({
  getGameState: vi.fn(),
  streamStartAdventure: vi.fn(),
  streamPlayerAction: vi.fn(),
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
  getEquipmentCombatStats: vi.fn(),
  getCharacterFeats: vi.fn(),
  getTTSStatus: vi.fn(),
  narrateLatest: vi.fn(),
  cachedAudioUrl: vi.fn((gid: number, id: string) => `/api/game/${gid}/tts/audio/${id}`),
  getGameImages: vi.fn(),
}))

function makeGameState(overrides: Partial<GameState> = {}): GameState {
  return {
    game_id: 1,
    name: 'Test Adventure',
    character: {
      id: 1,
      name: 'Aria',
      race: 'Elf',
      char_class: 'Wizard',
      level: 3,
      hp: 12,
      max_hp: 20,
      background: null,
      alignment: null,
    },
    world: { id: 1, name: 'Emberdeep' },
    game_state: {
      location: 'The Whispering Wood',
      visited_locations: [],
      active_quests: ['Find the amulet'],
      conditions: [],
      in_combat: false,
    },
    story_log: [
      { role: 'dm', content: 'You stand at the edge of the wood.', timestamp: '2026-07-13T10:00:00' },
    ],
    current_act: 1,
    xp: 120,
    ...overrides,
  }
}

function makeCombatant(overrides: Partial<Combatant> = {}): Combatant {
  return {
    id: 'player',
    name: 'Aria',
    side: 'player',
    max_hp: 20,
    current_hp: 20,
    armor_class: 15,
    initiative: 12,
    initiative_bonus: 2,
    speed: 30,
    conditions: [],
    attacks: [
      {
        name: 'Dagger',
        attack_bonus: 4,
        damage_dice_count: 1,
        damage_dice_sides: 4,
        damage_bonus: 2,
        damage_type: 'piercing',
      },
    ],
    ...overrides,
  }
}

const inCombatState: CombatState = {
  in_combat: true,
  is_active: true,
  round: 2,
  current_turn_id: 'player',
  encounter: {
    combatants: [
      makeCombatant(),
      makeCombatant({ id: 'goblin-1', name: 'Goblin', side: 'enemy', initiative: 15, current_hp: 7, max_hp: 7 }),
    ],
    turn_order_ids: ['goblin-1', 'player'],
    current_turn_index: 1,
    round_number: 2,
    started: true,
    log: [],
  },
}

function renderGameView() {
  return render(
    <MemoryRouter initialEntries={['/game/1']}>
      <Routes>
        <Route path="/game/:gameId" element={<GameView />} />
      </Routes>
    </MemoryRouter>,
  )
}

beforeAll(() => {
  // jsdom does not implement scrollIntoView (used for story auto-scroll).
  window.HTMLElement.prototype.scrollIntoView = vi.fn()
})

beforeEach(() => {
  vi.resetAllMocks()
  useGameStore.getState().reset()
  useGameStore.setState({ autoNarrate: false, error: null })

  vi.mocked(getGameState).mockResolvedValue(makeGameState())
  vi.mocked(getCombatState).mockResolvedValue({ in_combat: false })
  vi.mocked(getEquipmentCombatStats).mockResolvedValue({
    armor_class: 15,
    attacks: [],
    weapon: 'Dagger',
    body_armor: null,
    shield: null,
    weapon_properties: null,
    weapon_magic_bonus: 0,
  })
  vi.mocked(getCharacterFeats).mockResolvedValue({
    character_id: 1,
    character_name: 'Aria',
    level: 3,
    feats: [],
    asi_available: 0,
    asi_used: 0,
    asi_earned: 0,
    next_asi_level: 4,
  })
  vi.mocked(getTTSStatus).mockResolvedValue({
    configured: false,
    provider: '',
    model: '',
    voice: '',
    format: 'mp3',
    speed: 1,
  })
  vi.mocked(getGameImages).mockResolvedValue({ images: [], count: 0, configured: false })
  vi.mocked(getCharacter).mockResolvedValue({
    id: 1, name: 'Aria', race: 'Elf', char_class: 'Wizard', level: 3, background: 'Sage', alignment: 'neutral_good',
    strength: 8, dexterity: 14, constitution: 12, intelligence: 16, wisdom: 13, charisma: 10,
    max_hp: 20, current_hp: 12, armor_class: 15, speed: 30, backstory: null,
  })
  vi.mocked(getSkills).mockResolvedValue({
    character_id: 1, proficiencies: ['arcana'], expertise: [], skills: [], passive_scores: { perception: 11 }, feat_sources: {},
  })
  vi.mocked(getSavingThrowProficiencies).mockResolvedValue({
    character_id: 1, proficiencies: ['intelligence', 'wisdom'], bonus_by_ability: { strength: -1, dexterity: 2, constitution: 1, intelligence: 5, wisdom: 3, charisma: 0 }, feat_sources: {},
  })
  vi.mocked(listQuests).mockResolvedValue({ quests: [] })
  vi.mocked(streamPlayerAction).mockImplementation(
    async (_gid, _action, onChunk, onDone) => {
      onChunk('The door groans open.')
      onDone(false, ['Step inside'], undefined, [])
    },
  )
})

describe('GameView', () => {
  it('renders the loaded adventure with a compact HP · location · quest · act · XP strip', async () => {
    renderGameView()

    expect(screen.getByText(/Loading adventure/i)).toBeInTheDocument()
    expect(await screen.findByText(/You stand at the edge of the wood/i)).toBeInTheDocument()

    // Header + status strip essentials.
    expect(screen.getByText('Emberdeep')).toBeInTheDocument()
    expect(screen.getAllByText('The Whispering Wood').length).toBeGreaterThan(0)
    expect(screen.getByText('12/20')).toBeInTheDocument()
    expect(screen.getByText('1 quest')).toBeInTheDocument()
    expect(screen.getAllByText('Act 1').length).toBeGreaterThan(0)
    expect(screen.getAllByText('✦ 120 XP').length).toBeGreaterThan(0)
  })

  it('shows retry and return-home controls when the game fails to load', async () => {
    vi.mocked(getGameState).mockRejectedValueOnce(new Error('network down'))

    renderGameView()

    expect(await screen.findByText(/trail goes cold/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Try again/i })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Return home/i })).toHaveAttribute('href', '/')

    // Retrying re-runs the load and recovers.
    fireEvent.click(screen.getByRole('button', { name: /Try again/i }))
    expect(await screen.findByText(/You stand at the edge of the wood/i)).toBeInTheDocument()
  })

  it('keeps the Sheets label visible and opens the grouped tools sidebar', async () => {
    renderGameView()
    await screen.findByText(/You stand at the edge/)

    const sheets = screen.getByRole('button', { name: /Sheets/i })
    // The label is real text (not hidden on small screens).
    expect(sheets).toHaveTextContent('Sheets')

    fireEvent.click(sheets)

    expect(await screen.findByText('Character Sheet')).toBeInTheDocument()
    expect(screen.getByRole('complementary', { name: 'Game tools' })).toBeInTheDocument()
    // Tools stay grouped.
    expect(screen.getByText('Character')).toBeInTheDocument()
    expect(screen.getByText('Magic & Gear')).toBeInTheDocument()
    expect(screen.getByText('Adventure')).toBeInTheDocument()
    expect(screen.getByText('World')).toBeInTheDocument()
    expect(screen.getByText('System')).toBeInTheDocument()
  })

  it('lets the player edit a suggestion and use Shift+Enter without sending', async () => {
    renderGameView()
    const input = await screen.findByLabelText(/What do you do/i)
    fireEvent.click(screen.getByText('Look around'))
    expect(input).toHaveFocus()
    expect(input).toHaveValue('Look around')
    fireEvent.keyDown(input, { key: 'Enter', shiftKey: true })
    expect(streamPlayerAction).not.toHaveBeenCalled()
    fireEvent.keyDown(input, { key: 'Enter' })
    expect(streamPlayerAction).toHaveBeenCalledTimes(1)
  })

  it('offers a way back to the latest turn when reading earlier messages', async () => {
    renderGameView()
    const log = await screen.findByRole('log')
    Object.defineProperties(log, { scrollHeight: { value: 900 }, clientHeight: { value: 300 } })
    fireEvent.scroll(log, { target: { scrollTop: 40 } })
    fireEvent.click(screen.getByRole('button', { name: 'Latest turn' }))
    expect(log.scrollTop).toBeGreaterThanOrEqual(600)
    expect(log).toHaveFocus()
  })

  it('submits an action from the labelled composer', async () => {
    renderGameView()
    await screen.findByText(/You stand at the edge/)

    const input = screen.getByLabelText(/What do you do/i)
    // Mobile overflow guard: the input must be allowed to shrink.
    expect(input).toHaveClass('min-w-0')

    expect(screen.getByRole('button', { name: 'Act' })).toBeDisabled()
    fireEvent.change(input, { target: { value: 'I open the door' } })
    fireEvent.click(screen.getByRole('button', { name: 'Act' }))

    await waitFor(() =>
      expect(streamPlayerAction).toHaveBeenCalledWith(
        1,
        'I open the door',
        expect.any(Function),
        expect.any(Function),
        expect.any(Function),
        expect.any(AbortSignal),
      ),
    )
    expect(await screen.findByText(/The door groans open/i)).toBeInTheDocument()
    // AI suggestions render after the turn.
    expect(await screen.findByText(/Step inside/i)).toBeInTheDocument()
  })

  it('shows cached scene artwork without generating new images', async () => {
    vi.mocked(getGameImages).mockResolvedValue({
      images: [
        {
          type: 'scene',
          label: 'Whispering Wood at dusk',
          prompt: 'a dark wood',
          revised_prompt: null,
          url: '/api/game/1/images/0/file',
          model: 'test-image-model',
          size: '1024x1024',
          quality: 'standard',
          timestamp: '2026-07-13T10:00:00',
        },
      ],
      count: 1,
      configured: true,
    })

    renderGameView()

    expect(await screen.findByAltText('Whispering Wood at dusk')).toBeInTheDocument()
    expect(getGameImages).toHaveBeenCalledWith(1)
    // Loading a game must never fire a paid narration/image call on its own.
    expect(narrateLatest).not.toHaveBeenCalled()
  })

  it('shows initiative order and a distinct Actions control during combat', async () => {
    vi.mocked(getCombatState).mockResolvedValue(inCombatState)

    renderGameView()

    const initiative = await screen.findByRole('list', { name: /Initiative order/i })
    const entries = within(initiative).getAllByRole('listitem')
    // Sorted high → low: the goblin (15) acts before the player (12).
    expect(entries[0]).toHaveTextContent('Goblin')
    expect(entries[1]).toHaveTextContent('Aria')

    expect(screen.getByText('Your turn')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Actions/i })).toBeInTheDocument()
    // The freeform composer is replaced by the combat strip.
    expect(screen.queryByLabelText(/What do you do/i)).not.toBeInTheDocument()
  })

  it('switches between Chronicle, Character & Gear, and Quests tabs and toggles theme', async () => {
    renderGameView()
    await screen.findByText(/You stand at the edge of the wood/i)

    // Toggle theme from light to dark and back
    const themeBtn = screen.getByRole('button', { name: /Switch to dark mode/i })
    fireEvent.click(themeBtn)
    expect(document.documentElement.classList.contains('dark')).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: /Switch to light mode/i }))
    expect(document.documentElement.classList.contains('dark')).toBe(false)

    // Switch to Character & Gear workspace
    fireEvent.click(screen.getByRole('button', { name: 'Character & Gear' }))
    expect(await screen.findByRole('heading', { name: 'Ability Scores' })).toBeInTheDocument()

    // Switch to Quests workspace
    const primaryNav = screen.getByRole('navigation', { name: 'Primary' })
    fireEvent.click(within(primaryNav).getByRole('button', { name: 'Quests' }))
    expect(await screen.findByRole('heading', { name: 'Campaign Quest Log' })).toBeInTheDocument()
  })

  it('keeps other AI suggestions visible when selecting one and hides fallback Unarmed Strike', async () => {
    vi.mocked(getEquipmentCombatStats).mockResolvedValue({
      armor_class: 11,
      attacks: [
        { name: 'Quarterstaff', attack_bonus: 1, damage_dice_count: 1, damage_dice_sides: 6, damage_bonus: -1, damage_type: 'bludgeoning', ranged: false },
        { name: 'Unarmed Strike', attack_bonus: 1, damage_dice_count: 0, damage_dice_sides: 1, damage_bonus: 0, damage_type: 'bludgeoning', ranged: false },
      ],
      weapon: 'Quarterstaff',
      body_armor: null,
      shield: null,
      weapon_properties: null,
      weapon_magic_bonus: 0,
    })
    vi.mocked(streamPlayerAction).mockImplementationOnce(async (_gid, _action, onChunk, onDone) => {
      onChunk('You step forward.')
      await onDone(false, ['Inspect the door', 'Speak to the guard'], undefined, [], undefined)
    })

    renderGameView()
    await screen.findByText(/You stand at the edge of the wood/i)

    // Real weapon shown, fallback Unarmed Strike suppressed.
    expect(await screen.findByText('Quarterstaff')).toBeInTheDocument()
    expect(screen.queryByText('Unarmed Strike')).not.toBeInTheDocument()

    // Hero ledger link opens Character & Gear tab.
    fireEvent.click(screen.getByRole('button', { name: /View Sheet/i }))
    expect(await screen.findByRole('heading', { name: 'Ability Scores' })).toBeInTheDocument()
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Primary' })).getByRole('button', { name: 'Chronicle' }))

    const input = await screen.findByLabelText(/What do you do/i)
    fireEvent.change(input, { target: { value: 'Step forward' } })
    fireEvent.click(screen.getByRole('button', { name: /^Act$/i }))

    const first = await screen.findByRole('button', { name: /Inspect the door/i })
    const second = screen.getByRole('button', { name: /Speak to the guard/i })
    fireEvent.click(first)
    expect(input).toHaveValue('Inspect the door')
    expect(first).toHaveAttribute('aria-pressed', 'true')
    expect(second).toBeInTheDocument()
  })
})
