import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { RemindersStoppedNote } from '@/components/RemindersStoppedNote'
import { NavigationContext } from '@/navigation'
import * as reminders from '@/reminders'
import { findA11yViolations } from '@/test/axe'

vi.mock('@/reminders', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/reminders')>()),
  checkReminders: vi.fn(),
}))

function renderNote() {
  const go = vi.fn()
  const view = render(
    <NavigationContext.Provider value={{ go }}>
      <RemindersStoppedNote />
    </NavigationContext.Provider>,
  )
  return { go, ...view }
}

beforeEach(() => {
  window.localStorage.clear()
})

describe('RemindersStoppedNote', () => {
  it('says so when reminders stopped, and opens Settings', async () => {
    vi.mocked(reminders.checkReminders).mockResolvedValue('stopped')
    const { go } = renderNote()

    await userEvent.click(await screen.findByRole('button', { name: 'Open settings' }))

    expect(screen.getByRole('heading', { name: 'Reminders stopped on this phone' })).toBeInTheDocument()
    expect(go).toHaveBeenCalledWith('settings')
  })

  it.each(['none', 'ok', 'renewed'] as const)('stays out of the way when health is %s', async (health) => {
    vi.mocked(reminders.checkReminders).mockResolvedValue(health)
    renderNote()

    await vi.waitFor(() => expect(reminders.checkReminders).toHaveBeenCalled())
    expect(screen.queryByRole('heading')).not.toBeInTheDocument()
  })

  it('stays away for the rest of the day after "Not now"', async () => {
    vi.mocked(reminders.checkReminders).mockResolvedValue('stopped')
    const first = renderNote()
    await userEvent.click(await screen.findByRole('button', { name: 'Not now' }))
    first.unmount()
    vi.mocked(reminders.checkReminders).mockClear()

    renderNote()

    expect(screen.queryByRole('heading')).not.toBeInTheDocument()
    expect(reminders.checkReminders).not.toHaveBeenCalled()
  })

  it('has no accessibility violations', async () => {
    vi.mocked(reminders.checkReminders).mockResolvedValue('stopped')
    const { container } = renderNote()
    await screen.findByRole('heading')

    expect(await findA11yViolations(container)).toEqual([])
  })
})
