import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { Modal } from '@/components/Modal'

/** A stand-in for `window.visualViewport` that can "open the keyboard". */
function fakeViewport() {
  const listeners = new Set<() => void>()
  const viewport = {
    height: window.innerHeight,
    offsetTop: 0,
    addEventListener: (_: string, listener: () => void) => listeners.add(listener),
    removeEventListener: (_: string, listener: () => void) => listeners.delete(listener),
  }
  vi.stubGlobal('visualViewport', viewport)
  return {
    openKeyboard(height: number) {
      viewport.height = window.innerHeight - height
      listeners.forEach((listener) => listener())
    },
  }
}

const inset = () => document.documentElement.style.getPropertyValue('--keyboard-inset')

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('Modal', () => {
  it('closes with the close button', async () => {
    const onClose = vi.fn()
    render(
      <Modal title="Edit task" onClose={onClose}>
        <p>Body</p>
      </Modal>,
    )

    await userEvent.click(screen.getByRole('button', { name: 'Close' }))

    expect(onClose).toHaveBeenCalled()
  })

  it('moves above the keyboard and keeps the focused field in view', () => {
    const keyboard = fakeViewport()
    const scrollIntoView = vi.fn()
    render(
      <Modal title="New task" onClose={() => undefined}>
        <label>
          Task
          <input />
        </label>
      </Modal>,
    )
    const field = screen.getByLabelText('Task')
    field.scrollIntoView = scrollIntoView
    field.focus()

    act(() => keyboard.openKeyboard(300))

    expect(inset()).toBe('300px')
    expect(scrollIntoView).toHaveBeenCalledWith({ block: 'nearest' })
  })

  it('forgets the keyboard once closed', () => {
    const keyboard = fakeViewport()
    const { unmount } = render(
      <Modal title="New task" onClose={() => undefined}>
        <p>Body</p>
      </Modal>,
    )
    act(() => keyboard.openKeyboard(300))

    unmount()

    expect(inset()).toBe('')
  })
})
