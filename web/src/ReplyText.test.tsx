import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { ReplyText } from './ReplyText.tsx'

afterEach(cleanup)

describe('ReplyText', () => {
  it('renders bullet lines as a list with bold labels', () => {
    const { container } = render(<ReplyText text={'These apply:\n- **Core:** CS 107, CS 111\n- **WIM:** one course\nAnything else?'} />)
    const items = screen.getAllByRole('listitem')
    expect(items.map((li) => li.textContent)).toEqual(['Core: CS 107, CS 111', 'WIM: one course'])
    expect(screen.getByText('Core:').tagName).toBe('STRONG')
    expect([...container.querySelectorAll('p')].map((p) => p.textContent)).toEqual(['These apply:', 'Anything else?'])
  })

  it('splits bullets that arrive on one line', () => {
    render(<ReplyText text="Requirements: - **Math:** 26 units. - **Core:** CS 107 (or 107E)." />)
    expect(screen.getAllByRole('listitem').map((li) => li.textContent)).toEqual(['Math: 26 units.', 'Core: CS 107 (or 107E).'])
  })

  it('leaves ordinary dashes and plain text alone', () => {
    const { container } = render(<ReplyText text="Try a 3-4 unit class - maybe CS 106B." />)
    expect(container.textContent).toBe('Try a 3-4 unit class - maybe CS 106B.')
    expect(screen.queryByRole('list')).toBeNull()
  })

  it('never turns reply text into markup', () => {
    const { container } = render(<ReplyText text={'<img src=x onerror="alert(1)"> **<b>hi</b>**'} />)
    expect(container.querySelector('img')).toBeNull()
    expect(container.querySelector('b')).toBeNull()
    expect(container.textContent).toBe('<img src=x onerror="alert(1)"> <b>hi</b>')
  })
})
