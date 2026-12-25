/**
 * Character-creation wizard tests.
 *
 * Covers the four-step flow end-to-end against the real wizard components
 * with the API layer mocked: identity validation, free stepper navigation
 * with state preservation, quick build, ability-budget enforcement,
 * DSPy flavour generation, and the final create payload / background grant.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'

import CharacterCreation from '../CharacterCreation'
import {
  createCharacter,
  createStarterCharacter,
  generateCharacterFlavor,
  listBackgrounds,
  getBackground,
  setCharacterBackground,
  listAlignments,
  listStarterCharacters,
} from '../../stores/api'
import type {
  AlignmentSummary,
  BackgroundDetail,
  Character,
  SetBackgroundResult,
  StarterCharacter,
} from '../../types'

const { navigateMock } = vi.hoisted(() => ({ navigateMock: vi.fn() }))

vi.mock('react-router-dom', async (importOriginal) => {
  const actual = await importOriginal<typeof import('react-router-dom')>()
  return { ...actual, useNavigate: () => navigateMock }
})

vi.mock('../../stores/api', () => ({
  createCharacter: vi.fn(),
  createStarterCharacter: vi.fn(),
  generateCharacterFlavor: vi.fn(),
  listBackgrounds: vi.fn(),
  getBackground: vi.fn(),
  setCharacterBackground: vi.fn(),
  listAlignments: vi.fn(),
  listStarterCharacters: vi.fn(),
}))

const STARTER_LYRA: StarterCharacter = {
  id: 'lyra-starweaver',
  name: 'Lyra Starweaver',
  tagline: 'Keen-eyed elven scholar wielding elemental fire.',
  blurb: 'A former archivist turned arcane controller.',
  role: 'Arcane Controller',
  portrait_id: 'mage',
  tags: ['spellcaster', 'ranged'],
  race: 'Elf',
  char_class: 'Wizard',
  level: 1,
  background: 'Sage',
  alignment: 'neutral_good',
  strength: 8,
  dexterity: 13,
  constitution: 14,
  intelligence: 15,
  wisdom: 12,
  charisma: 10,
  skill_proficiencies: ['arcana', 'history', 'investigation', 'insight'],
  skill_expertise: [],
  tool_proficiencies: [],
  languages: ['common', 'elvish', 'draconic'],
  backstory: 'Cataloged star charts in the Silver Vault.',
  personality_traits: ['Always taking notes.'],
  ideal: 'Knowledge',
  bond: 'Mentor codex',
  flaw: 'Too curious',
  max_hp: 8,
  armor_class: 11,
  speed: 30,
  gold: 50,
  starting_weapon: 'Quarterstaff',
  spell_count: 9,
}

// --- Fixtures -----------------------------------------------------------

const SOLDIER: BackgroundDetail = {
  id: 'soldier',
  name: 'Soldier',
  description: 'War was your trade.',
  skill_proficiencies: ['athletics', 'intimidation'],
  tool_proficiencies_fixed: [],
  tool_proficiencies_choice: null,
  languages: [],
  extra_languages: 0,
  equipment: [{ name: 'Dagger', item_type: 'weapon', description: '', rarity: 'common', value: 2, weight: 1, quantity: 2 }],
  equipment_gold: 10,
  feature: { name: 'Military Rank', description: 'Soldiers loyal to your old company still respect you.' },
  personality_traits: [],
  ideals: [],
  bonds: [],
  flaws: [],
  variant_of: null,
}

const ALIGNMENTS: AlignmentSummary[] = [
  { id: 'lawful_good', name: 'Lawful Good', abbreviation: 'LG', ethics: 'lawful', morals: 'good', description: 'Honors the spirit and letter of the law.' },
  { id: 'chaotic_good', name: 'Chaotic Good', abbreviation: 'CG', ethics: 'chaotic', morals: 'good', description: 'Follows their conscience with little regard for law.' },
  { id: 'neutral', name: 'True Neutral', abbreviation: 'N', ethics: 'neutral', morals: 'neutral', description: 'Acts naturally, without prejudice or compulsion.' },
]

const CREATED_CHARACTER = { id: 7, name: 'Aria' } as unknown as Character
const BACKGROUND_RESULT = { success: true, character_id: 7, background: 'Soldier' } as unknown as SetBackgroundResult

// --- Helpers ------------------------------------------------------------

/** Render the wizard and let the registry/detail effects settle inside act. */
async function renderWizard() {
  render(
    <MemoryRouter>
      <CharacterCreation />
    </MemoryRouter>,
  )
  // A macrotask turn drains the pending promise chains (backgrounds, alignments, detail).
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0))
  })
}

const next = () => fireEvent.click(screen.getByRole('button', { name: /next/i }))
const jumpTo = (title: RegExp) => fireEvent.click(screen.getByRole('button', { name: title }))
const heading = (name: RegExp) => screen.getByRole('heading', { level: 2, name })

beforeEach(() => {
  vi.mocked(listBackgrounds).mockResolvedValue([
    { id: 'soldier', name: 'Soldier', description: '', skill_proficiencies: [], feature: null, variant_of: null },
  ])
  vi.mocked(getBackground).mockResolvedValue(SOLDIER)
  vi.mocked(listAlignments).mockResolvedValue(ALIGNMENTS)
  vi.mocked(listStarterCharacters).mockResolvedValue([])
  vi.mocked(createCharacter).mockResolvedValue(CREATED_CHARACTER)
  vi.mocked(createStarterCharacter).mockResolvedValue({ id: 91, name: 'Lyra Starweaver' } as unknown as Character)
  vi.mocked(setCharacterBackground).mockResolvedValue(BACKGROUND_RESULT)
  vi.mocked(generateCharacterFlavor).mockResolvedValue({
    name: 'Seraphina',
    backstory: 'Born to the saddle, sworn to the road.',
    personality_traits: ['Brave', 'Curious'],
    ideal: 'Honor',
    bond: 'My sister',
    flaw: 'Pride',
  })
  navigateMock.mockClear()
})

// --- Tests --------------------------------------------------------------

describe('CharacterCreation wizard', () => {
  it('starts on Identity and validates the name before advancing', async () => {
    await renderWizard()

    expect(heading(/identity/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /^Identity/ })).toHaveAttribute('aria-current', 'step')

    next()
    expect(screen.getByRole('alert')).toHaveTextContent(/give your hero a name/i)
    expect(heading(/identity/i)).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText(/character name/i), { target: { value: 'Aria' } })
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()

    next()
    expect(heading(/calling/i)).toBeInTheDocument()
  })

  it('preserves every choice while moving between steps', async () => {
    await renderWizard()

    fireEvent.change(screen.getByLabelText(/character name/i), { target: { value: 'Aria' } })
    fireEvent.click(screen.getByRole('button', { name: 'Elf' }))
    next()

    fireEvent.click(screen.getByRole('button', { name: 'Wizard' }))
    next()

    fireEvent.click(screen.getByRole('button', { name: /recommend for wizard/i }))
    next()

    fireEvent.change(screen.getByLabelText(/backstory/i), { target: { value: 'A tale of stars.' } })

    jumpTo(/^Identity/)
    expect(screen.getByLabelText(/character name/i)).toHaveValue('Aria')
    expect(screen.getByRole('button', { name: 'Elf' })).toHaveAttribute('aria-pressed', 'true')

    jumpTo(/^Calling/)
    expect(screen.getByRole('button', { name: 'Wizard' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByText(/Primary ability:/)).toHaveTextContent(/Intelligence/)

    jumpTo(/^Abilities/)
    expect((screen.getByLabelText('Intelligence') as HTMLInputElement).value).toBe('15')

    jumpTo(/^Story/)
    expect(screen.getByLabelText(/backstory/i)).toHaveValue('A tale of stars.')
  })

  it('quick build applies the recommended spread and fills an empty name', async () => {
    await renderWizard()

    jumpTo(/^Calling/)
    fireEvent.click(screen.getByRole('button', { name: 'Wizard' }))
    fireEvent.click(screen.getByRole('button', { name: /quick build wizard/i }))
    expect(screen.getByText(/recommended spread applied/i)).toBeInTheDocument()

    jumpTo(/^Identity/)
    expect(screen.getByLabelText(/character name/i)).toHaveValue('Alaric Spellwind')

    jumpTo(/^Abilities/)
    expect((screen.getByLabelText('Intelligence') as HTMLInputElement).value).toBe('15')
    expect((screen.getByLabelText('Constitution') as HTMLInputElement).value).toBe('14')
    expect((screen.getByLabelText('Strength') as HTMLInputElement).value).toBe('8')
  })

  it('blocks advancing when the ability budget is exceeded, and recommend fixes it', async () => {
    await renderWizard()

    jumpTo(/^Abilities/)
    for (const label of ['Strength', 'Dexterity', 'Constitution', 'Intelligence', 'Wisdom', 'Charisma']) {
      fireEvent.change(screen.getByLabelText(label), { target: { value: '20' } })
    }

    next()
    expect(screen.getByRole('alert')).toHaveTextContent(/standard-array budget/i)
    expect(heading(/abilities/i)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /recommend for fighter/i }))
    next()
    expect(heading(/story/i)).toBeInTheDocument()
  })

  it('generates flavour into the story fields and keeps everything editable', async () => {
    await renderWizard()

    jumpTo(/^Story/)
    // Traits are editable from the start, before any generation.
    expect(screen.getByLabelText('Personality trait 1')).toHaveValue('')

    fireEvent.click(screen.getByRole('button', { name: /generate character/i }))
    expect(await screen.findByDisplayValue('Born to the saddle, sworn to the road.')).toBeInTheDocument()

    expect(generateCharacterFlavor).toHaveBeenCalledWith({
      race: 'Human',
      char_class: 'Fighter',
      background: 'Soldier',
      alignment: 'lawful_good',
      strength: 15,
      dexterity: 13,
      constitution: 14,
      intelligence: 8,
      wisdom: 12,
      charisma: 10,
    })

    expect(screen.getByLabelText('Personality trait 1')).toHaveValue('Brave')
    expect(screen.getByLabelText('Personality trait 2')).toHaveValue('Curious')

    // Edit, add, and remove traits.
    fireEvent.change(screen.getByLabelText('Personality trait 2'), { target: { value: 'Reckless' } })
    expect(screen.getByLabelText('Personality trait 2')).toHaveValue('Reckless')

    fireEvent.click(screen.getByRole('button', { name: /add trait/i }))
    expect(screen.getByLabelText('Personality trait 3')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Remove personality trait 3' }))
    expect(screen.queryByLabelText('Personality trait 3')).not.toBeInTheDocument()
  })

  it('carries every field into the create payload and applies the background', async () => {
    await renderWizard()

    fireEvent.change(screen.getByLabelText(/character name/i), { target: { value: 'Aria' } })
    fireEvent.click(screen.getByRole('button', { name: 'Elf' }))
    fireEvent.click(screen.getByRole('button', { name: /^CG/ }))
    fireEvent.click(screen.getByRole('radio', { name: 'Knight' }))
    next()

    fireEvent.click(screen.getByRole('button', { name: 'Rogue' }))
    next()

    fireEvent.click(screen.getByRole('button', { name: /recommend for rogue/i }))
    next()

    fireEvent.change(screen.getByLabelText(/backstory/i), { target: { value: 'Raised on the docks.' } })
    fireEvent.change(screen.getByLabelText('Personality trait 1'), { target: { value: 'Quick with a joke' } })
    fireEvent.change(screen.getByLabelText('Ideal'), { target: { value: 'Freedom' } })
    fireEvent.change(screen.getByLabelText('Bond'), { target: { value: 'My crew' } })
    fireEvent.change(screen.getByLabelText('Flaw'), { target: { value: 'Greed' } })

    fireEvent.click(screen.getByRole('button', { name: /create hero/i }))

    await waitFor(() => expect(createCharacter).toHaveBeenCalledTimes(1))
    const payload = vi.mocked(createCharacter).mock.calls[0][0]
    expect(payload).toMatchObject({
      name: 'Aria',
      race: 'Elf',
      char_class: 'Rogue',
      alignment: 'chaotic_good',
      backstory: 'Raised on the docks.',
      personality_traits: ['Quick with a joke'],
      ideal: 'Freedom',
      bond: 'My crew',
      flaw: 'Greed',
      // Rogue quick spread: dex 15, con 14, cha 13, wis 12, int 10, str 8.
      strength: 8,
      dexterity: 15,
      constitution: 14,
      intelligence: 10,
      wisdom: 12,
      charisma: 13,
    })
    // Background is applied by its own endpoint, and the decorative portrait is never sent.
    expect(payload).not.toHaveProperty('background')
    expect(payload).not.toHaveProperty('portrait')

    expect(setCharacterBackground).toHaveBeenCalledWith(7, 'Soldier', true)
    expect(navigateMock).toHaveBeenCalledWith('/world/new', { state: { characterId: 7 } })
  })

  it('jumps back to the first invalid step when creating', async () => {
    await renderWizard()

    jumpTo(/^Story/)
    fireEvent.click(screen.getByRole('button', { name: /create hero/i }))

    expect(heading(/identity/i)).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent(/name before creating/i)
    expect(createCharacter).not.toHaveBeenCalled()
  })

  it('surfaces a submit failure without navigating away', async () => {
    vi.mocked(createCharacter).mockRejectedValueOnce(new Error('backend down'))
    await renderWizard()

    fireEvent.change(screen.getByLabelText(/character name/i), { target: { value: 'Aria' } })
    jumpTo(/^Story/)
    fireEvent.click(screen.getByRole('button', { name: /create hero/i }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/failed to create character/i)
    expect(navigateMock).not.toHaveBeenCalled()
  })

  it('launches a starter hero directly to world selection', async () => {
    vi.mocked(listStarterCharacters).mockResolvedValue([STARTER_LYRA])
    await renderWizard()

    fireEvent.click(screen.getByRole('button', { name: 'Play Lyra Starweaver' }))

    await waitFor(() => expect(createStarterCharacter).toHaveBeenCalledWith('lyra-starweaver'))
    expect(navigateMock).toHaveBeenCalledWith('/world/new', { state: { characterId: 91 } })
  })

  it('loads a starter hero into the wizard for customization', async () => {
    vi.mocked(listStarterCharacters).mockResolvedValue([STARTER_LYRA])
    await renderWizard()

    fireEvent.click(screen.getByRole('button', { name: 'Customize Lyra Starweaver' }))

    expect(screen.getByRole('status')).toHaveTextContent(/Loaded Lyra Starweaver into the wizard/i)
    expect(screen.getByLabelText(/character name/i)).toHaveValue('Lyra Starweaver')
    expect(screen.getByRole('button', { name: 'Elf' })).toHaveAttribute('aria-pressed', 'true')

    jumpTo(/^Calling/)
    expect(screen.getByRole('button', { name: 'Wizard' })).toHaveAttribute('aria-pressed', 'true')

    jumpTo(/^Abilities/)
    expect((screen.getByLabelText('Intelligence') as HTMLInputElement).value).toBe('15')

    jumpTo(/^Story/)
    expect(screen.getByLabelText(/backstory/i)).toHaveValue('Cataloged star charts in the Silver Vault.')
  })
})
