import { describe, it, expect, vi } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/react'
import BattleMap from '../BattleMap'
import type { Encounter } from '../../types'

function makeEncounter(overrides: Partial<Encounter> = {}): Encounter {
  return {
    combatants: [
      {
        id: 'player',
        name: 'Kaelen',
        side: 'player',
        max_hp: 30,
        current_hp: 26,
        armor_class: 16,
        initiative: 19,
        initiative_bonus: 3,
        speed: 30,
        conditions: [],
        x: 2,
        y: 2,
        attacks: [
          {
            name: 'Longsword',
            attack_bonus: 6,
            damage_dice_count: 1,
            damage_dice_sides: 8,
            damage_bonus: 3,
            damage_type: 'slashing',
          },
          {
            name: 'Longbow',
            attack_bonus: 6,
            damage_dice_count: 1,
            damage_dice_sides: 8,
            damage_bonus: 3,
            damage_type: 'piercing',
            ranged: true,
          },
        ],
      },
      {
        id: 'enemy_1',
        name: 'Goblin',
        side: 'enemy',
        max_hp: 7,
        current_hp: 7,
        armor_class: 13,
        initiative: 15,
        initiative_bonus: 2,
        speed: 30,
        conditions: [],
        x: 6,
        y: 2,
        attacks: [],
      },
    ],
    turn_order_ids: ['player', 'enemy_1'],
    current_turn_index: 0,
    round_number: 1,
    started: true,
    log: [],
    battlemap: {
      width: 8,
      height: 5,
      theme: 'bridge',
      label: 'Frostspire Stone Bridge',
      tiles: Array.from({ length: 5 }, (_, y) =>
        Array.from({ length: 8 }, (_, x) => (x === 5 && y === 2 ? 'cover' : 'floor')),
      ),
    },
    ...overrides,
  }
}

describe('BattleMap', () => {
  it('renders grid, sorted initiative list, movement tiles, and range-checked attacks', () => {
    const onMove = vi.fn()
    const onAttack = vi.fn()
    render(
      <BattleMap
        encounter={makeEncounter()}
        currentTurnId="player"
        roundNumber={1}
        isPlayerTurn
        onMove={onMove}
        onAttack={onAttack}
        onOpenActions={vi.fn()}
        onNextTurn={vi.fn()}
        onResolveEnemyTurn={vi.fn()}
      />,
    )

    const init = screen.getByRole('list', { name: /Initiative order/i })
    const items = within(init).getAllByRole('listitem')
    expect(items[0]).toHaveTextContent('Kaelen')
    expect(items[1]).toHaveTextContent('Goblin')

    // Click a reachable tile to move
    fireEvent.click(screen.getByRole('button', { name: /Move to \(3, 2\)/i }))
    expect(onMove).toHaveBeenCalledWith(3, 2)

    // Melee Longsword is out of range (20 ft away); Longbow is in range.
    expect(screen.getByRole('button', { name: /Longsword/i })).toBeDisabled()
    const bowBtn = screen.getByRole('button', { name: /Longbow/i })
    expect(bowBtn).not.toBeDisabled()
    fireEvent.click(bowBtn)
    expect(onAttack).toHaveBeenCalledWith('player', 'enemy_1', expect.objectContaining({ name: 'Longbow' }), true)
  })

  it('toggles grid overlay and collapses the map stage', () => {
    render(
      <BattleMap
        encounter={makeEncounter()}
        currentTurnId="player"
        roundNumber={1}
        isPlayerTurn
        onMove={vi.fn()}
        onAttack={vi.fn()}
        onOpenActions={vi.fn()}
        onNextTurn={vi.fn()}
        onResolveEnemyTurn={vi.fn()}
      />,
    )

    const gridBtn = screen.getByRole('button', { name: /Grid Overlay/i })
    expect(gridBtn).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(gridBtn)
    expect(gridBtn).toHaveAttribute('aria-pressed', 'false')

    const collapseBtn = screen.getByRole('button', { name: /Collapse battlemap/i })
    fireEvent.click(collapseBtn)
    expect(screen.getByRole('button', { name: /Expand battlemap/i })).toHaveAttribute('aria-expanded', 'false')
  })

  it('offers Resolve Enemy Turn on an enemy turn', () => {
    const onResolve = vi.fn()
    render(
      <BattleMap
        encounter={makeEncounter()}
        currentTurnId="enemy_1"
        roundNumber={1}
        isPlayerTurn={false}
        onMove={vi.fn()}
        onAttack={vi.fn()}
        onOpenActions={vi.fn()}
        onNextTurn={vi.fn()}
        onResolveEnemyTurn={onResolve}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: /Resolve Goblin's Turn/i }))
    expect(onResolve).toHaveBeenCalledTimes(1)
  })

  it('uses compact numbered enemy labels, filters fallback unarmed strike, respects spent actions, and opens spells', () => {
    const onOpenSpells = vi.fn()
    const enc = makeEncounter({
      combatants: [
        {
          id: 'player',
          name: 'Lyra Starweaver',
          side: 'player',
          max_hp: 8,
          current_hp: 8,
          armor_class: 11,
          initiative: 9,
          initiative_bonus: 1,
          speed: 30,
          conditions: [],
          spent_actions: ['attack', 'action'],
          x: 2,
          y: 2,
          attacks: [
            { name: 'Quarterstaff', attack_bonus: 1, damage_dice_count: 1, damage_dice_sides: 6, damage_bonus: -1, damage_type: 'bludgeoning' },
            { name: 'Unarmed Strike', attack_bonus: 1, damage_dice_count: 0, damage_dice_sides: 1, damage_bonus: 0, damage_type: 'bludgeoning' },
          ],
        },
        {
          id: 'enemy_1',
          name: 'Goblin 1',
          side: 'enemy',
          max_hp: 7,
          current_hp: 5,
          armor_class: 15,
          initiative: 20,
          initiative_bonus: 0,
          speed: 30,
          conditions: [],
          x: 3,
          y: 2,
          attacks: [],
        },
        {
          id: 'enemy_2',
          name: 'Goblin 2',
          side: 'enemy',
          max_hp: 7,
          current_hp: 7,
          armor_class: 15,
          initiative: 20,
          initiative_bonus: 0,
          speed: 30,
          conditions: [],
          x: 4,
          y: 2,
          attacks: [],
        },
      ],
      turn_order_ids: ['enemy_1', 'enemy_2', 'player'],
    })
    render(
      <BattleMap
        encounter={enc}
        currentTurnId="player"
        roundNumber={1}
        isPlayerTurn
        onMove={vi.fn()}
        onAttack={vi.fn()}
        onOpenActions={vi.fn()}
        onOpenSpells={onOpenSpells}
        onNextTurn={vi.fn()}
        onResolveEnemyTurn={vi.fn()}
      />,
    )

    expect(screen.getByText('G1 · 5')).toBeInTheDocument()
    expect(screen.getByText('G2 · 7')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Unarmed Strike/i })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Quarterstaff/i })).toBeDisabled()
    expect(screen.getByText('Action used')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Spells/i }))
    expect(onOpenSpells).toHaveBeenCalledTimes(1)
  })
})
