import { describe, it, expect, vi, beforeEach } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useParams } from 'react-router-dom'

import WorldGeneration from '../WorldGeneration'
import {
  createGame,
  createStarterCharacter,
  generateWorld,
  launchStarterAdventure,
  listAdventures,
  listCharacters,
  listStarterCharacters,
} from '../../stores/api'
import type { AdventureSummary, Character, StarterCharacter } from '../../types'

/* ------------------------------------------------------------------ *
 * WorldGeneration — pick a hero, then open a ready-made adventure or
 * forge a world. Covers: the preselected hero from Home, selecting an
 * existing hero, the six illustrated tone choices, requiring a hero
 * before starting, generation (and recovery from failure), preserving
 * the starter adventures, and independent loading/error/retry states.
 * ------------------------------------------------------------------ */

vi.mock('../../stores/api', () => ({
  listCharacters: vi.fn(),
  listAdventures: vi.fn(),
  listStarterCharacters: vi.fn(),
  createStarterCharacter: vi.fn(),
  generateWorld: vi.fn(),
  createGame: vi.fn(),
  launchStarterAdventure: vi.fn(),
}))

function makeStarter(overrides: Partial<StarterCharacter> = {}): StarterCharacter {
  return {
    id: 'torin-ironshield',
    name: 'Torin Ironshield',
    tagline: 'Stalwart dwarf shield-bearer.',
    blurb: 'Hardened in mountain garrisons.',
    role: 'Frontline Tank',
    portrait_id: 'knight',
    tags: ['melee', 'tank'],
    race: 'Dwarf',
    char_class: 'Fighter',
    level: 1,
    background: 'Soldier',
    alignment: 'lawful_good',
    strength: 15,
    dexterity: 12,
    constitution: 14,
    intelligence: 8,
    wisdom: 13,
    charisma: 10,
    skill_proficiencies: ['athletics', 'intimidation'],
    skill_expertise: [],
    tool_proficiencies: ['land_vehicle', 'dice_set'],
    languages: ['common', 'dwarvish'],
    backstory: 'Held the causeway.',
    personality_traits: ['Stalwart'],
    ideal: 'Duty',
    bond: 'Iron insignia',
    flaw: 'Slow to trust stealth',
    max_hp: 12,
    armor_class: 18,
    speed: 25,
    gold: 70,
    starting_weapon: 'Longsword',
    spell_count: 0,
    ...overrides,
  }
}

function makeCharacter(overrides: Partial<Character> = {}): Character {
  return {
    id: 1,
    name: 'Kaira Emberfall',
    race: 'Elf',
    char_class: 'Wizard',
    level: 3,
    background: 'Sage',
    alignment: 'Neutral Good',
    strength: 8,
    dexterity: 14,
    constitution: 12,
    intelligence: 16,
    wisdom: 13,
    charisma: 11,
    max_hp: 22,
    current_hp: 18,
    armor_class: 13,
    speed: 30,
    backstory: null,
    ...overrides,
  }
}

function makeAdventure(overrides: Partial<AdventureSummary> = {}): AdventureSummary {
  return {
    id: 'sunken-crypt',
    name: 'The Sunken Crypt',
    tagline: 'A drowned oath beneath the marsh',
    blurb: 'Villagers speak of a bell that rings below the water.',
    tone: 'Gothic Horror',
    recommended_level: 2,
    tags: ['dungeon', 'undead'],
    ...overrides,
  }
}

function GameRoute() {
  const { gameId } = useParams()
  return <div>game-{gameId}</div>
}

/** Render the view in a router; `characterId` mimics Home's navigation state. */
function renderWorld(characterId?: number) {
  const entry = {
    pathname: '/world/new',
    state: characterId === undefined ? null : { characterId },
  }
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <Routes>
        <Route path="/world/new" element={<WorldGeneration />} />
        <Route path="/character/new" element={<div>character-creation-route</div>} />
        <Route path="/game/:gameId" element={<GameRoute />} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('WorldGeneration', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(listCharacters).mockResolvedValue([])
    vi.mocked(listAdventures).mockResolvedValue([])
    vi.mocked(listStarterCharacters).mockResolvedValue([])
    vi.mocked(createStarterCharacter).mockResolvedValue(
      makeCharacter({ id: 55, name: 'Torin Ironshield', race: 'Dwarf', char_class: 'Fighter', level: 1, max_hp: 12, current_hp: 12, armor_class: 18 }),
    )
    vi.mocked(generateWorld).mockResolvedValue({
      id: 3,
      name: 'Ashen Reach',
      description: 'A realm of cinders.',
      tone: 'Heroic Fantasy',
    })
    vi.mocked(createGame).mockResolvedValue({ game_id: 7 })
    vi.mocked(launchStarterAdventure).mockResolvedValue({ world_id: 5 })
  })

  it('shows the hero preselected on Home', async () => {
    vi.mocked(listCharacters).mockResolvedValue([makeCharacter()])

    renderWorld(1)

    expect(await screen.findAllByText('Kaira Emberfall')).not.toHaveLength(0)
    expect(screen.getByText(/Level 3 Elf Wizard/)).toBeInTheDocument()
    expect(screen.getByText(/HP 18\/22/)).toBeInTheDocument()
    expect(screen.getByText('Selected')).toBeInTheDocument()
  })

  it('warns when the preselected hero no longer exists', async () => {
    vi.mocked(listCharacters).mockResolvedValue([makeCharacter({ id: 2, name: 'Bram' })])

    renderWorld(99)

    expect(await screen.findByText(/That hero could not be found/i)).toBeInTheDocument()
  })

  it('lets the player select an existing hero', async () => {
    vi.mocked(listCharacters).mockResolvedValue([
      makeCharacter({ id: 1, name: 'Kaira' }),
      makeCharacter({ id: 2, name: 'Bram Ironfoot', char_class: 'Fighter' }),
    ])

    renderWorld()

    const heroGroup = await screen.findByRole('group', { name: 'Your heroes' })
    fireEvent.click(within(heroGroup).getByRole('button', { name: /Bram Ironfoot/i }))

    expect(within(heroGroup).getByRole('button', { name: /Bram Ironfoot/i })).toHaveAttribute(
      'aria-pressed',
      'true',
    )

    const generate = screen.getByRole('button', { name: /Forge World & Begin Adventure/i })
    expect(generate).toBeEnabled()
    fireEvent.click(generate)

    expect(vi.mocked(generateWorld)).toHaveBeenCalledWith({
      tone: 'Heroic Fantasy',
      character_id: 2,
    })
  })

  it('requires a hero before a campaign can start', async () => {
    renderWorld()

    expect(await screen.findByText(/You have no heroes yet/i)).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: /Forge World & Begin Adventure/i }),
    ).toBeDisabled()
    expect(screen.getByText(/Choose a hero above to forge a world/i)).toBeInTheDocument()
  })

  it('renders six distinct illustrated tone choices with descriptions', async () => {
    renderWorld()

    const toneGroup = await screen.findByRole('group', { name: 'Campaign tone' })
    const choices = within(toneGroup).getAllByRole('button')
    expect(choices).toHaveLength(6)

    // Every choice has its own artwork.
    const artSources = Array.from(toneGroup.querySelectorAll('img')).map((img) =>
      img.getAttribute('src'),
    )
    expect(artSources).toHaveLength(6)
    expect(new Set(artSources).size).toBe(6)

    expect(within(toneGroup).getByText(/A hopeful realm of noble quests/i)).toBeInTheDocument()
    expect(within(toneGroup).getByText(/every victory costs something/i)).toBeInTheDocument()
    expect(within(toneGroup).getByText(/the night always seems to be listening/i)).toBeInTheDocument()

    fireEvent.click(within(toneGroup).getByRole('button', { name: /Gothic Horror/i }))
    expect(within(toneGroup).getByRole('button', { name: /Gothic Horror/i })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    expect(screen.getByText(/Selected tone:/)).toHaveTextContent('Gothic Horror')
  })

  it('forges a world with the chosen tone and opens the game', async () => {
    vi.mocked(listCharacters).mockResolvedValue([makeCharacter()])

    renderWorld(1)

    await screen.findAllByText('Kaira Emberfall')
    fireEvent.click(screen.getByRole('button', { name: /Dark Fantasy/i }))
    fireEvent.click(screen.getByRole('button', { name: /Forge World & Begin Adventure/i }))

    expect(await screen.findByText('game-7')).toBeInTheDocument()
    expect(vi.mocked(generateWorld)).toHaveBeenCalledWith({
      tone: 'Dark Fantasy',
      character_id: 1,
    })
    expect(vi.mocked(createGame)).toHaveBeenCalledWith({
      name: 'New Adventure',
      character_id: 1,
      world_id: 3,
    })
  })

  it('shows a loading state and blocks a double start while forging', async () => {
    vi.mocked(listCharacters).mockResolvedValue([makeCharacter()])
    vi.mocked(generateWorld).mockImplementation(() => new Promise(() => {}))

    renderWorld(1)

    await screen.findAllByText('Kaira Emberfall')
    const generate = screen.getByRole('button', { name: /Forge World & Begin Adventure/i })
    fireEvent.click(generate)

    expect(screen.getByRole('status')).toHaveTextContent(/Mapping regions/i)
    expect(screen.getByRole('button', { name: /weaving your world/i })).toBeDisabled()
    expect(vi.mocked(generateWorld)).toHaveBeenCalledTimes(1)
  })

  it('recovers from a failed world generation with Try Again', async () => {
    vi.mocked(listCharacters).mockResolvedValue([makeCharacter()])
    vi.mocked(generateWorld).mockRejectedValueOnce(new Error('boom'))

    renderWorld(1)

    await screen.findAllByText('Kaira Emberfall')
    fireEvent.click(screen.getByRole('button', { name: /Forge World & Begin Adventure/i }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/world could not be forged/i)

    fireEvent.click(screen.getByRole('button', { name: 'Try Again' }))

    expect(await screen.findByText('game-7')).toBeInTheDocument()
    expect(vi.mocked(generateWorld)).toHaveBeenCalledTimes(2)
  })

  it('keeps the ready-made adventures and starts one', async () => {
    vi.mocked(listCharacters).mockResolvedValue([makeCharacter()])
    vi.mocked(listAdventures).mockResolvedValue([makeAdventure()])

    renderWorld(1)

    await screen.findAllByText('Kaira Emberfall')
    fireEvent.click(screen.getByRole('button', { name: /Ready-Made Adventures/i }))

    expect(await screen.findByText('The Sunken Crypt')).toBeInTheDocument()
    expect(screen.getByText(/A drowned oath beneath the marsh/i)).toBeInTheDocument()
    expect(screen.getByText('dungeon')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /The Sunken Crypt/i }))

    expect(await screen.findByText('game-7')).toBeInTheDocument()
    expect(vi.mocked(launchStarterAdventure)).toHaveBeenCalledWith('sunken-crypt')
    expect(vi.mocked(createGame)).toHaveBeenCalledWith({
      name: 'The Sunken Crypt',
      character_id: 1,
      world_id: 5,
    })
  })

  it('retries a failed adventure list without losing the section', async () => {
    vi.mocked(listAdventures)
      .mockRejectedValueOnce(new Error('down'))
      .mockResolvedValueOnce([makeAdventure()])

    renderWorld()
    fireEvent.click(screen.getByRole('button', { name: /Ready-Made Adventures/i }))

    expect(await screen.findByText(/Couldn't load the ready-made adventures/i)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByText('The Sunken Crypt')).toBeInTheDocument()
    expect(vi.mocked(listAdventures)).toHaveBeenCalledTimes(2)
  })

  it('retries a failed hero list', async () => {
    vi.mocked(listCharacters)
      .mockRejectedValueOnce(new Error('down'))
      .mockResolvedValueOnce([makeCharacter()])

    renderWorld()

    expect(await screen.findByText(/Couldn't load your heroes/i)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findAllByText('Kaira Emberfall')).not.toHaveLength(0)
    expect(vi.mocked(listCharacters)).toHaveBeenCalledTimes(2)
  })

  it('shows an empty state when no ready-made adventures exist', async () => {
    renderWorld()
    fireEvent.click(screen.getByRole('button', { name: /Ready-Made Adventures/i }))

    expect(
      await screen.findByText(/No ready-made adventures are available/i),
    ).toBeInTheDocument()
  })

  it('recruits and selects a starter hero directly inside Choose Your Hero', async () => {
    vi.mocked(listStarterCharacters).mockResolvedValue([makeStarter()])

    renderWorld()

    expect(await screen.findByText(/You have no heroes yet/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Forge World & Begin Adventure/i })).toBeDisabled()

    fireEvent.click(screen.getByRole('button', { name: 'Recruit & Select Torin Ironshield' }))

    expect(vi.mocked(createStarterCharacter)).toHaveBeenCalledWith('torin-ironshield')
    expect(await screen.findByText('Selected')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Forge World & Begin Adventure/i })).toBeEnabled()
  })

  it('collapses starter recruiter when a hero is preselected and filters duplicates', async () => {
    vi.mocked(listCharacters).mockResolvedValue([
      makeCharacter({ id: 1, name: 'Torin Ironshield', race: 'Dwarf', char_class: 'Fighter', level: 1 }),
    ])
    vi.mocked(listStarterCharacters).mockResolvedValue([
      makeStarter(),
      makeStarter({ id: 'lyra-starweaver', name: 'Lyra Starweaver', race: 'Elf', char_class: 'Wizard' }),
    ])

    renderWorld(1)

    const toggle = await screen.findByRole('button', { name: /\+ Recruit a starter hero/i })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('button', { name: 'Recruit & Select Lyra Starweaver' })).not.toBeInTheDocument()

    fireEvent.click(toggle)
    expect(screen.getByRole('button', { name: 'Recruit & Select Lyra Starweaver' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Recruit & Select Torin Ironshield' })).not.toBeInTheDocument()
  })
})
