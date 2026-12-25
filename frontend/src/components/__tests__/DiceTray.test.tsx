import { describe, it, expect, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import DiceTray from '../DiceTray'

describe('DiceTray', () => {
  it('rolls dice, switches adv/dis modes, and logs the result', () => {
    const onLog = vi.fn()
    const randomSpy = vi.spyOn(Math, 'random').mockReturnValueOnce(0.5).mockReturnValueOnce(0.9).mockReturnValueOnce(0.2)

    render(<DiceTray onLogRoll={onLog} />)
    expect(screen.getByRole('status')).toHaveTextContent('Ready to roll')

    fireEvent.click(screen.getByRole('button', { name: 'd20' }))
    expect(screen.getByRole('status')).toHaveTextContent('1d20 → 11')

    fireEvent.click(screen.getByRole('button', { name: 'Adv' }))
    fireEvent.click(screen.getByRole('button', { name: 'd20' }))
    expect(screen.getByRole('status')).toHaveTextContent('1d20 (adv: 19, 5) → 19')

    fireEvent.click(screen.getByRole('button', { name: 'Log' }))
    expect(onLog).toHaveBeenCalledWith('Rolled 1d20 (adv: 19, 5) → 19')

    randomSpy.mockRestore()
  })
})
