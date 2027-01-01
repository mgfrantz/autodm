import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'

import MarkdownProse from '../MarkdownProse'

describe('MarkdownProse', () => {
  it('renders bold, italic, inline code, paragraphs, and bullet lists', () => {
    const { container } = render(
      <MarkdownProse
        content={[
          'Inside **The Pick & Lantern**, *500 gold* awaits with `Detect Magic`.',
          '',
          '- Ask about the curse',
          '- Head into the mines',
        ].join('\n')}
      />,
    )

    expect(container.querySelector('strong')?.textContent).toBe('The Pick & Lantern')
    expect(container.querySelector('em')?.textContent).toBe('500 gold')
    expect(container.querySelector('code')?.textContent).toBe('Detect Magic')
    const items = screen.getAllByRole('listitem')
    expect(items).toHaveLength(2)
    expect(items[0]).toHaveTextContent('Ask about the curse')
    expect(items[1]).toHaveTextContent('Head into the mines')
    expect(container.textContent).not.toContain('**')
  })

  it('escapes raw HTML instead of injecting DOM nodes', () => {
    const { container } = render(<MarkdownProse content="<img src=x onerror=alert(1)>" />)
    expect(container.querySelector('img')).toBeNull()
    expect(container.textContent).toContain('<img src=x onerror=alert(1)>')
  })

  it('shows a streaming cursor when streaming is true', () => {
    const { container } = render(<MarkdownProse content="Arcane fire flares" streaming />)
    expect(container.querySelector('.animate-pulse')).not.toBeNull()
  })
})
