import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { type Auth, AuthContext } from '@/authContext'
import { AuthScreen } from '@/screens/AuthScreen'
import { findA11yViolations } from '@/test/axe'
import { fail, mockApi, ok } from '@/test/mockApi'

vi.mock('@/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api')>()),
  api: (await import('@/test/mockApi')).mockApi,
}))

const EMAIL = 'ada@example.com'

function renderAuth() {
  const auth: Auth = {
    user: null,
    loading: false,
    login: vi.fn().mockResolvedValue(null),
    register: vi.fn().mockResolvedValue(null),
    logout: vi.fn(),
    deleteAccount: vi.fn(),
    setUser: vi.fn(),
  }
  return render(
    <AuthContext.Provider value={auth}>
      <AuthScreen />
    </AuthContext.Provider>,
  )
}

/** Answer each reset call the way a working API does. */
function resetApi(answers: Partial<Record<string, Promise<unknown>>> = {}) {
  mockApi.GET.mockReturnValue(ok({ available: true }))
  mockApi.POST.mockImplementation((path: string) => {
    const answer = answers[path]
    if (answer) return answer
    if (path === '/auth/password-reset/code') return ok({ token: 'from-code' })
    return ok(undefined)
  })
}

async function askForReset() {
  await userEvent.click(await screen.findByRole('button', { name: 'Forgot password?' }))
  await userEvent.type(screen.getByLabelText('Email'), EMAIL)
  await userEvent.click(screen.getByRole('button', { name: 'Send reset link' }))
  await screen.findByRole('heading', { name: 'Check your email' })
}

async function enterCode(code = '481072') {
  await userEvent.type(screen.getByLabelText('Code from the email'), code)
  await userEvent.click(screen.getByRole('button', { name: 'Continue' }))
}

beforeEach(() => {
  mockApi.GET.mockReset()
  mockApi.POST.mockReset()
})

afterEach(() => {
  window.history.replaceState(null, '', '/')
})

describe('Forgot password', () => {
  it('is hidden while reset is unavailable', async () => {
    mockApi.GET.mockReturnValue(ok({ available: false }))
    renderAuth()
    await screen.findByRole('heading', { name: 'Sign in' })

    expect(screen.queryByRole('button', { name: 'Forgot password?' })).not.toBeInTheDocument()
  })

  it('sends the reset email for the typed address', async () => {
    resetApi()
    renderAuth()

    await askForReset()

    expect(mockApi.POST).toHaveBeenCalledWith('/auth/password-reset/request', { body: { email: EMAIL } })
  })

  it('moves to a new password after a right code', async () => {
    resetApi()
    renderAuth()
    await askForReset()

    await enterCode()

    expect(await screen.findByRole('heading', { name: 'Choose a new password' })).toBeInTheDocument()
  })

  it('says when a code is wrong', async () => {
    resetApi({ '/auth/password-reset/code': fail({ detail: 'RESET_CODE_WRONG' }) })
    renderAuth()
    await askForReset()

    await enterCode()

    expect(await screen.findByRole('alert')).toHaveTextContent("That code isn't right")
  })

  it('offers a new email once the reset no longer works', async () => {
    resetApi({ '/auth/password-reset/code': fail({ detail: 'RESET_INVALID' }) })
    renderAuth()
    await askForReset()

    await enterCode()

    expect(await screen.findByRole('button', { name: 'Send a new email' })).toBeInTheDocument()
  })

  it('saves the new password with the token and returns to sign in', async () => {
    resetApi()
    renderAuth()
    await askForReset()
    await enterCode()

    await userEvent.type(await screen.findByLabelText('New password'), 'lighthouse-orbit-maple')
    await userEvent.click(screen.getByRole('button', { name: 'Save new password' }))

    expect(await screen.findByRole('status')).toHaveTextContent('Password changed')
    expect(mockApi.POST).toHaveBeenCalledWith('/auth/password-reset/confirm', {
      body: { token: 'from-code', password: 'lighthouse-orbit-maple' },
    })
  })

  it('shows why a new password is refused', async () => {
    resetApi({
      '/auth/password-reset/confirm': fail({
        detail: { code: 'RESET_PASSWORD_INVALID', reason: 'Password must not contain your email' },
      }),
    })
    renderAuth()
    await askForReset()
    await enterCode()

    await userEvent.type(await screen.findByLabelText('New password'), 'ada-is-my-password')
    await userEvent.click(screen.getByRole('button', { name: 'Save new password' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('must not contain your email')
  })

  it('has no accessibility violations on the code step', async () => {
    resetApi()
    const { container } = renderAuth()
    await askForReset()

    expect(await findA11yViolations(container)).toEqual([])
  })
})

describe('Reset link', () => {
  it('opens the new password step and clears the token from the address', async () => {
    window.history.replaceState(null, '', '/#reset=link-token')
    resetApi()
    renderAuth()

    expect(await screen.findByRole('heading', { name: 'Choose a new password' })).toBeInTheDocument()
    expect(window.location.hash).toBe('')
  })

  it('says when the link no longer works', async () => {
    window.history.replaceState(null, '', '/#reset=old-token')
    resetApi({ '/auth/password-reset/check': fail({ detail: 'RESET_INVALID' }) })
    renderAuth()

    expect(await screen.findByRole('heading', { name: 'This reset no longer works' })).toBeInTheDocument()
  })
})
