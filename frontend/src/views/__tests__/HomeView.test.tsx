import { describe, it, expect, vi, beforeEach } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'

import HomeView from '../HomeView'
import { createStarterCharacter, listCharacters, listGames, listStarterCharacters, listWorlds } from '../../stores/api'
import type { Character, StarterCharacter } from '../../types'

/* ------------------------------------------------------------------ *
 * HomeView — the campaign book cover.
 *
 * Covers the phase-1 behaviour: the illustrated AutoDM banner, the
 * Continue Adventure section coming first with campaign details and
 * /art/campaign.svg covers, the single New Adventure CTA into
 * character creation, heroes launching worlds, and the independent
 * loading / empty / partial-error / retry states that replaced the
 * old silent Promise.all failure.
 * ------------------------------------------------------------------ */

vi.mock('../../stores/api', () => ({
  listCharacters: vi.fn(),
  listGames: vi.fn(),
  listWorlds: vi.fn(),
  listStarterCharacters: vi.fn(),
  createStarterCharacter: vi.fn(),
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

function makeGame(overrides: Record<string, unknown> = {}) {
  return {
    id: 1,
    name: 'The Shattered Crown',
    character_name: 'Kaira',
    world_name: 'Emberfall',
    updated_at: '2026-12-14T10:30:00',
    ...overrides,
  }
}

/** Render the home view inside a router with stubs for the routes it links to. */
function renderHome() {
  return render(
    <MemoryRouter initialEntries={['/']}>
      <Routes>
        <Route path="/" element={<HomeView />} />
        <Route path="/character/new" element={<div>character-creation-route</div>} />
        <Route path="/world/new" element={<div>world-generation-route</div>} />
        <Route path="/game/:gameId" element={<div>game-route</div>} />
      </Routes>
    </MemoryRouter>,
  )
}

/** The <section> that contains the given heading. */
function sectionOfHeading(name: string | RegExp): HTMLElement {
  return screen.getByRole('heading', { name }).closest('section') as HTMLElement
}

/** True when `later` appears after `earlier` in the document. */
function followsEarlier(earlier: HTMLElement, later: HTMLElement): boolean {
  return Boolean(earlier.compareDocumentPosition(later) & Node.DOCUMENT_POSITION_FOLLOWING)
}

describe('HomeView', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(listGames).mockResolvedValue([])
    vi.mocked(listCharacters).mockResolvedValue([])
    vi.mocked(listStarterCharacters).mockResolvedValue([])
    vi.mocked(createStarterCharacter).mockResolvedValue(makeCharacter({ id: 42, name: 'Torin Ironshield' }))
  })

  it('renders the wide illustrated AutoDM banner', async () => {
    renderHome()
    await screen.findByText(/no adventures in progress yet/i)

    expect(screen.getByRole('heading', { level: 1, name: 'AutoDM' })).toBeInTheDocument()
    expect(screen.getByText(/guided by your AI Dungeon Master/i)).toBeInTheDocument()

    const art = screen.getByTestId('banner-art')
    expect(art).toHaveAttribute('src', '/art/campaign.svg')
  })

  it('shows loading skeletons per section while fetching', () => {
    vi.mocked(listGames).mockReturnValue(new Promise(() => {}))
    vi.mocked(listCharacters).mockReturnValue(new Promise(() => {}))

    renderHome()

    const continueSection = sectionOfHeading(/continue adventure/i)
    const heroesSection = sectionOfHeading(/your heroes/i)

    expect(continueSection).toHaveAttribute('aria-busy', 'true')
    expect(heroesSection).toHaveAttribute('aria-busy', 'true')
    expect(screen.getByText(/loading your adventures/i)).toBeInTheDocument()
    expect(screen.getByText(/loading your heroes/i)).toBeInTheDocument()

    // Nothing leaks through while loading — no error, no empty state, no cards.
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(screen.queryByText(/no adventures in progress/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/no heroes yet/i)).not.toBeInTheDocument()
  })

  it('shows empty states when there are no campaigns and no heroes', async () => {
    renderHome()

    expect(await screen.findByText(/no adventures in progress yet/i)).toBeInTheDocument()
    expect(await screen.findByText(/no heroes yet/i)).toBeInTheDocument()

    // The way forward is still one click away.
    expect(screen.getByRole('link', { name: /begin a new adventure/i })).toBeInTheDocument()
  })

  it('renders campaign cards with illustrated covers and details', async () => {
    vi.mocked(listGames).mockResolvedValue([
      makeGame(),
      makeGame({
        id: 2,
        name: "The Hollow King's Rest",
        character_name: 'Borin',
        world_name: 'Grimhollow',
        updated_at: null,
      }),
    ])

    renderHome()

    expect(await screen.findByText('The Shattered Crown')).toBeInTheDocument()
    expect(screen.getByText('Kaira in Emberfall')).toBeInTheDocument()
    expect(screen.getByText("The Hollow King's Rest")).toBeInTheDocument()
    expect(screen.getByText('Borin in Grimhollow')).toBeInTheDocument()

    // One "Updated" stamp per campaign that has a date; none for a null date.
    expect(screen.getAllByText(/^Updated/i)).toHaveLength(1)

    // Every campaign card carries the /art/campaign.svg cover.
    const covers = screen.getAllByTestId('campaign-cover')
    expect(covers).toHaveLength(2)
    for (const cover of covers) {
      expect(cover).toHaveAttribute('src', '/art/campaign.svg')
    }
  })

  it('links each campaign straight into its game', async () => {
    vi.mocked(listGames).mockResolvedValue([makeGame()])

    renderHome()

    const link = await screen.findByRole('link', { name: /the shattered crown/i })
    expect(link).toHaveAttribute('href', '/game/1')

    fireEvent.click(link)
    expect(await screen.findByText('game-route')).toBeInTheDocument()
  })

  it('keeps new adventure in the banner and lists campaigns before heroes', async () => {
    vi.mocked(listGames).mockResolvedValue([makeGame()])
    vi.mocked(listCharacters).mockResolvedValue([makeCharacter()])

    renderHome()
    await screen.findByText('The Shattered Crown')
    await screen.findByText('Kaira Emberfall')

    const banner = screen.getByRole('heading', { level: 1, name: 'AutoDM' })
    const continueHeading = screen.getByRole('heading', { name: /continue adventure/i })
    const newLink = screen.getByRole('link', { name: /begin a new adventure/i })
    const heroesHeading = screen.getByRole('heading', { name: /your heroes/i })

    expect(followsEarlier(banner, newLink)).toBe(true)
    expect(followsEarlier(newLink, continueHeading)).toBe(true)
    expect(followsEarlier(continueHeading, heroesHeading)).toBe(true)
  })

  it('offers exactly one New Adventure CTA into character creation', async () => {
    renderHome()
    await screen.findByText(/no adventures in progress yet/i)

    const ctas = screen.getAllByRole('link', { name: /begin a new adventure/i })
    expect(ctas).toHaveLength(1)
    expect(ctas[0]).toHaveAttribute('href', '/character/new')

    // No stray world-generation shortcut — the hero flow starts with a character.
    expect(screen.queryByRole('link', { name: /generate world/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /create character/i })).not.toBeInTheDocument()

    fireEvent.click(ctas[0])
    expect(await screen.findByText('character-creation-route')).toBeInTheDocument()
  })

  it('lets an existing hero launch a new world', async () => {
    vi.mocked(listCharacters).mockResolvedValue([
      makeCharacter({ id: 1 }),
      makeCharacter({ id: 2, name: 'Borin Stonehelm', race: 'Dwarf', char_class: 'Fighter' }),
    ])

    renderHome()

    const borinCard = (await screen.findAllByTestId('hero-card')).find((card) =>
      within(card).queryByText('Borin Stonehelm'),
    ) as HTMLElement

    fireEvent.click(
      within(borinCard).getByRole('button', { name: /launch new world/i }),
    )
    expect(await screen.findByText('world-generation-route')).toBeInTheDocument()
  })

  it('shows a retryable error for adventures while heroes still load', async () => {
    vi.mocked(listGames).mockRejectedValue(new Error('network down'))
    vi.mocked(listCharacters).mockResolvedValue([makeCharacter()])

    renderHome()

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(/couldn't load your adventures/i)
    expect(alert).toHaveTextContent(/check your connection/i)
    expect(within(alert).getByRole('button', { name: /retry/i })).toBeInTheDocument()

    // The heroes section carried on and rendered its card.
    expect(await screen.findByText('Kaira Emberfall')).toBeInTheDocument()
    const heroesSection = sectionOfHeading(/your heroes/i)
    expect(within(heroesSection).queryByRole('alert')).not.toBeInTheDocument()
  })

  it('shows a retryable error for heroes while adventures still load', async () => {
    vi.mocked(listGames).mockResolvedValue([makeGame()])
    vi.mocked(listCharacters).mockRejectedValue(new Error('network down'))

    renderHome()

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(/couldn't load your heroes/i)

    // The adventures section carried on and rendered its card.
    expect(await screen.findByText('The Shattered Crown')).toBeInTheDocument()
    const continueSection = sectionOfHeading(/continue adventure/i)
    expect(within(continueSection).queryByRole('alert')).not.toBeInTheDocument()
  })

  it('shows independent errors when both endpoints fail', async () => {
    vi.mocked(listGames).mockRejectedValue(new Error('down'))
    vi.mocked(listCharacters).mockRejectedValue(new Error('down'))

    renderHome()

    expect(await screen.findByText(/couldn't load your adventures/i)).toBeInTheDocument()
    expect(await screen.findByText(/couldn't load your heroes/i)).toBeInTheDocument()

    // Two alerts, one per section — nothing is silently swallowed.
    expect(screen.getAllByRole('alert')).toHaveLength(2)

    // The single CTA stays reachable even with the backend down.
    expect(screen.getByRole('link', { name: /begin a new adventure/i })).toBeInTheDocument()
  })

  it('retries a failed adventures fetch without refetching heroes', async () => {
    vi.mocked(listGames)
      .mockRejectedValueOnce(new Error('network down'))
      .mockResolvedValue([makeGame()])
    vi.mocked(listCharacters).mockResolvedValue([])

    renderHome()

    fireEvent.click(await screen.findByRole('button', { name: /retry/i }))

    expect(await screen.findByText('The Shattered Crown')).toBeInTheDocument()
    expect(vi.mocked(listGames)).toHaveBeenCalledTimes(2)
    expect(vi.mocked(listCharacters)).toHaveBeenCalledTimes(1)
  })

  it('retries a failed heroes fetch without refetching adventures', async () => {
    vi.mocked(listGames).mockResolvedValue([])
    vi.mocked(listCharacters)
      .mockRejectedValueOnce(new Error('network down'))
      .mockResolvedValue([makeCharacter()])

    renderHome()

    fireEvent.click(await screen.findByRole('button', { name: /retry/i }))

    expect(await screen.findByText('Kaira Emberfall')).toBeInTheDocument()
    expect(vi.mocked(listCharacters)).toHaveBeenCalledTimes(2)
    expect(vi.mocked(listGames)).toHaveBeenCalledTimes(1)
  })

  it('never fetches worlds (the unused request is gone)', async () => {
    renderHome()
    await screen.findByText(/no adventures in progress yet/i)

    expect(vi.mocked(listWorlds)).not.toHaveBeenCalled()
  })

  it('renders starter heroes below Your Heroes and launches straight into world selection', async () => {
    vi.mocked(listStarterCharacters).mockResolvedValue([makeStarter()])

    renderHome()

    const starterHeading = await screen.findByRole('heading', { name: /starter heroes/i })
    const heroesHeading = screen.getByRole('heading', { name: /your heroes/i })
    expect(followsEarlier(heroesHeading, starterHeading)).toBe(true)

    fireEvent.click(screen.getByRole('button', { name: 'Play Torin Ironshield' }))

    expect(vi.mocked(createStarterCharacter)).toHaveBeenCalledWith('torin-ironshield')
    expect(await screen.findByText('world-generation-route')).toBeInTheDocument()
  })
})
