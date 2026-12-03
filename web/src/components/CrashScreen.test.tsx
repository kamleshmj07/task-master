import { ErrorBoundary } from '@sentry/react'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { CrashScreen } from '@/components/CrashScreen'

function Broken(): never {
  throw new Error('render failed')
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('CrashScreen', () => {
  it('replaces a crashed app with a way to reload', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined)
    const reload = vi.fn()
    vi.stubGlobal('location', { ...window.location, reload })
    render(
      <ErrorBoundary fallback={<CrashScreen />}>
        <Broken />
      </ErrorBoundary>,
    )

    await userEvent.click(screen.getByRole('button', { name: 'Reload' }))

    expect(screen.getByRole('heading', { name: 'Something went wrong' })).toBeInTheDocument()
    expect(reload).toHaveBeenCalled()
  })
})
