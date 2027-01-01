import { describe, it, expect, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'

import StarterHeroGrid from '../StarterHeroGrid'
import type { StarterCharacter } from '../../../types'

const TORIN: StarterCharacter = {
  id: 'torin-ironshield',
  name: 'Torin Ironshield',
  tagline: 'Stalwart dwarf shield-bearer holding the line.',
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
  backstory: 'Held the causeway for twelve winters.',
  personality_traits: ['Stalwart', 'Neat'],
  ideal: 'Duty',
  bond: 'Iron insignia',
  flaw: 'Slow to trust stealth',
  max_hp: 12,
  armor_class: 18,
  speed: 25,
  gold: 70,
  starting_weapon: 'Longsword',
  spell_count: 0,
}

const LYRA: StarterCharacter = {
  ...TORIN,
  id: 'lyra-starweaver',
  name: 'Lyra Starweaver',
  tagline: 'Keen-eyed elven scholar wielding elemental fire.',
  role: 'Arcane Controller',
  portrait_id: 'mage',
  race: 'Elf',
  char_class: 'Wizard',
  background: 'Sage',
  max_hp: 8,
  armor_class: 11,
  speed: 30,
  gold: 50,
  starting_weapon: 'Quarterstaff',
  spell_count: 9,
}

describe('StarterHeroGrid', () => {
  it('renders starter cards with combat stats and spell count when applicable', () => {
    render(
      <StarterHeroGrid
        starters={[TORIN, LYRA]}
        busyId={null}
        onQuickStart={vi.fn()}
        onCustomize={vi.fn()}
      />,
    )

    expect(screen.getByText('Torin Ironshield')).toBeInTheDocument()
    expect(screen.getByText('HP 12')).toBeInTheDocument()
    expect(screen.getByText('AC 18')).toBeInTheDocument()
    expect(screen.getByText('Longsword')).toBeInTheDocument()
    expect(screen.getByText('Lyra Starweaver')).toBeInTheDocument()
    expect(screen.getByText('9 spells')).toBeInTheDocument()
    expect(screen.queryByText('0 spells')).not.toBeInTheDocument()
  })

  it('invokes onQuickStart and onCustomize with the chosen hero', () => {
    const onQuickStart = vi.fn()
    const onCustomize = vi.fn()
    render(
      <StarterHeroGrid
        starters={[TORIN]}
        busyId={null}
        primaryLabel="Launch"
        onQuickStart={onQuickStart}
        onCustomize={onCustomize}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: 'Launch Torin Ironshield' }))
    expect(onQuickStart).toHaveBeenCalledWith(TORIN)

    fireEvent.click(screen.getByRole('button', { name: 'Customize Torin Ironshield' }))
    expect(onCustomize).toHaveBeenCalledWith(TORIN)
  })

  it('disables all buttons and shows preparing state while busy', () => {
    render(
      <StarterHeroGrid
        starters={[TORIN, LYRA]}
        busyId="torin-ironshield"
        onQuickStart={vi.fn()}
        onCustomize={vi.fn()}
      />,
    )

    const torinBtn = screen.getByRole('button', { name: 'Play Torin Ironshield' })
    expect(torinBtn).toHaveTextContent('Preparing…')
    expect(torinBtn).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Play Lyra Starweaver' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Customize Torin Ironshield' })).toBeDisabled()
  })
})
