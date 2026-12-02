import type { PushSubscriptionRead } from '@task-master/api-client'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { RemindersCard } from '@/components/RemindersCard'
import * as push from '@/push'
import { findA11yViolations } from '@/test/axe'
import { fail, mockApi, ok } from '@/test/mockApi'

vi.mock('@/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api')>()),
  api: (await import('@/test/mockApi')).mockApi,
}))

vi.mock('@/push', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/push')>()),
  pushSupport: vi.fn(),
  currentSubscription: vi.fn(),
  subscribe: vi.fn(),
}))

const ENDPOINT = 'https://fcm.googleapis.com/fcm/send/phone'

// Made with the server's key ("BPublic" decodes to these bytes).
const SERVER_KEY = Array.from(push.base64UrlToBytes('BPublic'))

const browserSubscription = {
  endpoint: ENDPOINT,
  options: { applicationServerKey: new Uint8Array(SERVER_KEY).buffer },
  toJSON: () => ({ endpoint: ENDPOINT, keys: { p256dh: 'p256', auth: 'auth' } }),
  unsubscribe: vi.fn(() => Promise.resolve(true)),
} as unknown as PushSubscription

function saved(overrides: Partial<PushSubscriptionRead> = {}): PushSubscriptionRead {
  return {
    endpoint: ENDPOINT,
    morning_enabled: true,
    morning_hour: 8,
    evening_enabled: true,
    evening_hour: 19,
    alerts_enabled: true,
    ...overrides,
  }
}

/** The server: reminders are configured; `lookup` answers with `existing`. */
function mockServer(existing: PushSubscriptionRead | null) {
  mockApi.GET.mockImplementation(() => ok({ available: true, public_key: 'BPublic' }))
  mockApi.POST.mockImplementation((path: string) => {
    if (path === '/push/subscriptions/lookup') return existing ? ok(existing) : fail({ detail: 'Not found' })
    return ok(null)
  })
  mockApi.PUT.mockImplementation((_path: string, options: { body: Partial<PushSubscriptionRead> }) =>
    ok(saved(options.body)),
  )
}

function permission(value: NotificationPermission) {
  vi.stubGlobal('Notification', { permission: value })
}

beforeEach(() => {
  window.localStorage.clear()
  vi.mocked(push.pushSupport).mockReturnValue('supported')
  vi.mocked(push.currentSubscription).mockResolvedValue(null)
  vi.mocked(push.subscribe).mockResolvedValue(browserSubscription)
  permission('default')
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('RemindersCard', () => {
  it('explains how to install first on an iPhone in Safari', async () => {
    vi.mocked(push.pushSupport).mockReturnValue('install-first')

    render(<RemindersCard />)

    expect(await screen.findByText(/once Task Master is on your home screen/)).toBeInTheDocument()
    expect(screen.getByText('Add to Home Screen')).toBeInTheDocument()
    expect(mockApi.GET).not.toHaveBeenCalled()
  })

  it('says so when the browser cannot show reminders', async () => {
    vi.mocked(push.pushSupport).mockReturnValue('unsupported')

    render(<RemindersCard />)

    expect(await screen.findByText(/This browser can’t show reminders/)).toBeInTheDocument()
  })

  it('says so when the server has no reminders set up', async () => {
    mockApi.GET.mockImplementation(() => ok({ available: false, public_key: null }))

    render(<RemindersCard />)

    expect(await screen.findByText(/aren’t available yet/)).toBeInTheDocument()
  })

  it('points to the settings when notifications are blocked', async () => {
    mockServer(null)
    permission('denied')

    render(<RemindersCard />)

    expect(await screen.findByText(/Notifications are blocked/)).toBeInTheDocument()
  })

  it('turns reminders on with the default hours', async () => {
    mockServer(null)
    render(<RemindersCard />)

    await userEvent.click(await screen.findByRole('button', { name: 'Turn on reminders' }))

    expect(push.subscribe).toHaveBeenCalledWith('BPublic')
    expect(mockApi.PUT).toHaveBeenCalledWith('/push/subscriptions', {
      body: expect.objectContaining({ endpoint: ENDPOINT, keys: { p256dh: 'p256', auth: 'auth' }, morning_hour: 8 }),
    })
    expect(await screen.findByLabelText('Morning: your three for today')).toBeChecked()
  })

  it('offers to try again when subscribing fails', async () => {
    mockServer(null)
    vi.mocked(push.subscribe).mockRejectedValue(new Error('push service down'))
    render(<RemindersCard />)

    await userEvent.click(await screen.findByRole('button', { name: 'Turn on reminders' }))

    expect(await screen.findByRole('status')).toHaveTextContent("Reminders couldn't be turned on")
    expect(screen.getByRole('button', { name: 'Turn on reminders' })).toBeEnabled()
  })

  it('shows the saved settings of a subscribed phone', async () => {
    vi.mocked(push.currentSubscription).mockResolvedValue(browserSubscription)
    mockServer(saved({ evening_enabled: false, morning_hour: 7 }))

    render(<RemindersCard />)

    expect(await screen.findByLabelText('Evening: routines still open')).not.toBeChecked()
    expect(screen.getAllByRole('combobox')[0]).toHaveValue('7')
  })

  it('saves a new hour straight away', async () => {
    vi.mocked(push.currentSubscription).mockResolvedValue(browserSubscription)
    mockServer(saved())
    render(<RemindersCard />)
    const [morningHour] = await screen.findAllByRole('combobox')

    await userEvent.selectOptions(morningHour!, '06:00')

    expect(mockApi.PUT).toHaveBeenCalledWith('/push/subscriptions', {
      body: expect.objectContaining({ morning_hour: 6, evening_hour: 19 }),
    })
  })

  it('sends a test reminder', async () => {
    vi.mocked(push.currentSubscription).mockResolvedValue(browserSubscription)
    mockServer(saved())
    render(<RemindersCard />)

    await userEvent.click(await screen.findByRole('button', { name: 'Send a test reminder' }))

    expect(mockApi.POST).toHaveBeenCalledWith('/push/test', { body: { endpoint: ENDPOINT } })
    expect(await screen.findByRole('status')).toHaveTextContent('Test reminder sent')
  })

  it('turns reminders off on this phone', async () => {
    vi.mocked(push.currentSubscription).mockResolvedValue(browserSubscription)
    mockServer(saved())
    render(<RemindersCard />)

    await userEvent.click(await screen.findByRole('button', { name: 'Turn off reminders on this phone' }))

    expect(mockApi.POST).toHaveBeenCalledWith('/push/subscriptions/remove', { body: { endpoint: ENDPOINT } })
    expect(browserSubscription.unsubscribe).toHaveBeenCalled()
    expect(await screen.findByRole('button', { name: 'Turn on reminders' })).toBeInTheDocument()
  })

  it('says reminders stopped when they were on here but are not now', async () => {
    window.localStorage.setItem('task-master:reminders-on', '1')
    mockServer(null)

    render(<RemindersCard />)

    expect(await screen.findByRole('status')).toHaveTextContent('Reminders stopped on this phone')
    expect(screen.getByRole('button', { name: 'Turn on reminders' })).toBeInTheDocument()
  })

  it('renews a subscription made with an old key without asking', async () => {
    const oldSubscription = {
      ...browserSubscription,
      endpoint: `${ENDPOINT}-old`,
      options: { applicationServerKey: new Uint8Array([9, 9, 9]).buffer },
      unsubscribe: vi.fn(() => Promise.resolve(true)),
    } as unknown as PushSubscription
    vi.mocked(push.currentSubscription).mockResolvedValueOnce(oldSubscription).mockResolvedValue(browserSubscription)
    mockServer(saved({ morning_hour: 6 }))

    render(<RemindersCard />)

    expect(await screen.findByLabelText('Morning: your three for today')).toBeChecked()
    expect(oldSubscription.unsubscribe).toHaveBeenCalled()
    expect(mockApi.PUT).toHaveBeenCalledWith('/push/subscriptions', {
      body: expect.objectContaining({ endpoint: ENDPOINT, morning_hour: 6 }),
    })
  })

  it('remembers turning reminders on in this browser', async () => {
    mockServer(null)
    render(<RemindersCard />)

    await userEvent.click(await screen.findByRole('button', { name: 'Turn on reminders' }))

    await screen.findByLabelText('Morning: your three for today')
    expect(window.localStorage.getItem('task-master:reminders-on')).toBe('1')
  })

  it('has no accessibility violations when on', async () => {
    vi.mocked(push.currentSubscription).mockResolvedValue(browserSubscription)
    mockServer(saved())
    const { container } = render(<RemindersCard />)
    await screen.findByLabelText('Morning: your three for today')

    expect(await findA11yViolations(container)).toEqual([])
  })
})
