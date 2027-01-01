import { describe, it, expect, vi, beforeEach } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import SpellsPanel from '../SpellsPanel'

const { castCombatSpellMock, magicMissile, mageHand } = vi.hoisted(() => {
  const mm = {
    id: 'magic_missile',
    name: 'Magic Missile',
    level: 1,
    school: 'evocation',
    description: 'Three darts of force.',
    casting_time: '1 action',
    range: '120 feet',
    components: 'V, S',
    material_description: '',
    duration: 'instantaneous',
    concentration: false,
    ritual: false,
    requires_attack_roll: false,
    save_ability: null,
    damage_dice_count: 3,
    damage_dice_sides: 4,
    damage_bonus: 3,
    damage_type: 'force',
    healing_dice_count: 0,
    healing_dice_sides: 0,
    healing_bonus: 0,
    at_higher_levels_dice: 1,
    parsed_components: { verbal: true, somatic: true, material: false, material_description: '', material_cost_gp: 0, material_consumed: false },
  }
  const mh = {
    ...mm,
    id: 'mage_hand',
    name: 'Mage Hand',
    level: 0,
    school: 'conjuration',
    damage_dice_count: 0,
    damage_dice_sides: 0,
    damage_bonus: 0,
    damage_type: '',
  }
  return {
    castCombatSpellMock: vi.fn(),
    magicMissile: mm,
    mageHand: mh,
  }
})

vi.mock('../../stores/api', () => ({
  getSpellbook: vi.fn().mockResolvedValue({
    char_class: 'wizard',
    level: 1,
    caster_type: 'full',
    casting_style: 'prepared',
    casting_ability: 'int',
    known_spells: ['mage_hand', 'magic_missile'],
    prepared_spells: ['magic_missile'],
    slots: [{ level: 1, max: 2, used: 0, available: 2 }],
    castable_spells: [mageHand, magicMissile],
  }),
  getCharacter: vi.fn().mockResolvedValue({
    id: 1,
    name: 'Lyra',
    intelligence: 15,
  }),
  getSpellRegistry: vi.fn().mockResolvedValue([mageHand, magicMissile]),
  initializeSpellbook: vi.fn(),
  learnSpell: vi.fn(),
  togglePrepareSpell: vi.fn(),
  castSpell: vi.fn(),
  castCombatSpell: (...args: unknown[]) => castCombatSpellMock(...args),
}))

describe('SpellsPanel', () => {
  beforeEach(() => {
    castCombatSpellMock.mockReset()
  })

  it('uses high-contrast light/dark school badges and casts against selected combat target', async () => {
    const onCombatCast = vi.fn()
    castCombatSpellMock.mockResolvedValue({
      result: {
        success: true,
        message: 'Cast Magic Missile',
        slot_level: 1,
        spell: magicMissile,
        damage: 11,
        healing: 0,
        hit: null,
        made_save: null,
        rolled_attack: null,
        damage_type: 'force',
        target_id: 'enemy_2',
        target_name: 'Goblin 2',
        target_remaining_hp: 0,
        target_max_hp: 7,
        story_entry: '✨ Lyra casts Magic Missile at Goblin 2 — deals 11 force damage.',
      },
      encounter: { combatants: [], turn_order_ids: [], current_turn_index: 0, round_number: 1, started: true, log: [] },
      combat_active: true,
      winner: null,
    })

    render(
      <SpellsPanel
        characterId={1}
        combatContext={{
          gameId: 2,
          enemies: [
            { id: 'enemy_1', name: 'Goblin 1', side: 'enemy', max_hp: 7, current_hp: 5, armor_class: 15, initiative: 20, initiative_bonus: 0, speed: 30, conditions: [], attacks: [] },
            { id: 'enemy_2', name: 'Goblin 2', side: 'enemy', max_hp: 7, current_hp: 7, armor_class: 15, initiative: 20, initiative_bonus: 0, speed: 30, conditions: [], attacks: [] },
          ],
          defaultTargetId: 'enemy_1',
          spentActions: [],
          onCombatCast,
        }}
      />,
    )

    await waitFor(() => expect(screen.getByText('conjuration')).toBeInTheDocument())
    expect(screen.getByText('conjuration').className).toContain('text-amber-900')
    expect(screen.getByText('conjuration').className).toContain('dark:text-amber-300')

    // Open CastConsole for Magic Missile
    const castButtons = screen.getAllByRole('button', { name: 'Cast' })
    fireEvent.click(castButtons[1])

    const targetSelect = screen.getByLabelText(/Target/i)
    expect(targetSelect).toHaveValue('enemy_1')
    fireEvent.change(targetSelect, { target: { value: 'enemy_2' } })
    fireEvent.click(screen.getByRole('button', { name: 'Cast Magic Missile' }))

    await waitFor(() => {
      expect(castCombatSpellMock).toHaveBeenCalledWith(2, {
        spell_id: 'magic_missile',
        slot_level: 1,
        target_id: 'enemy_2',
      })
    })
    expect(onCombatCast).toHaveBeenCalledTimes(1)
  })
})
