import { describe, it, expect, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import CombatActionsPanel from '../CombatActionsPanel'
import type { Combatant } from '../../types'

vi.mock('../../stores/api', () => ({
  listCombatActions: vi.fn().mockResolvedValue([
    { key: 'dash', name: 'Dash', description: 'Double speed', cost: 'one action', requires_target: false },
    { key: 'off-hand-attack', name: 'Off-Hand Attack', description: 'Bonus attack', cost: 'bonus action', requires_target: true },
  ]),
  performCombatAction: vi.fn(),
}))

function makePlayer(spent: string[] = []): Combatant {
  return {
    id: 'player',
    name: 'Lyra',
    side: 'player',
    max_hp: 8,
    current_hp: 8,
    armor_class: 11,
    initiative: 9,
    initiative_bonus: 1,
    speed: 30,
    conditions: [],
    spent_actions: spent,
    attacks: [],
  }
}

describe('CombatActionsPanel', () => {
  it('exposes dialog semantics, closes on Escape, and marks spent/blocked actions', async () => {
    const onClose = vi.fn()
    render(
      <CombatActionsPanel
        gameId={1}
        player={makePlayer(['action'])}
        enemies={[]}
        onClose={onClose}
        onResult={vi.fn()}
      />,
    )

    const dialog = screen.getByRole('dialog', { name: /Combat Actions/i })
    expect(dialog).toHaveAttribute('aria-modal', 'true')

    await waitFor(() => expect(screen.getByRole('button', { name: /Dash/i })).toBeInTheDocument())
    expect(screen.getByRole('button', { name: /Dash/i })).toBeDisabled()
    expect(screen.getByRole('button', { name: /Off-Hand Attack/i })).toBeDisabled()

    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)
  })
})
