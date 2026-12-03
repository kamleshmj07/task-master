import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import * as push from '@/push'
import { checkReminders, madeWithKey, rememberRemindersOn, remindersWereOn } from '@/reminders'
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

// "AQID" is the bytes 1, 2, 3; "BAUG" is 4, 5, 6.
const KEY = 'AQID'

function browserSubscription(endpoint: string, key: number[] | null): PushSubscription {
  return {
    endpoint,
    options: { applicationServerKey: key ? new Uint8Array(key).buffer : null },
    toJSON: () => ({ endpoint, keys: { p256dh: 'p256', auth: 'auth' } }),
    unsubscribe: vi.fn(() => Promise.resolve(true)),
  } as unknown as PushSubscription
}

const OLD = browserSubscription('https://fcm.googleapis.com/fcm/send/old', [4, 5, 6])
const CURRENT = browserSubscription('https://fcm.googleapis.com/fcm/send/new', [1, 2, 3])

function server({ saved }: { saved: boolean }) {
  mockApi.GET.mockImplementation(() => ok({ available: true, public_key: KEY }))
  mockApi.POST.mockImplementation((path: string) =>
    path === '/push/subscriptions/lookup' && saved
      ? ok({ endpoint: 'x', morning_hour: 7 })
      : path === '/push/subscriptions/lookup'
        ? fail({ detail: 'Not found' })
        : ok(null),
  )
  mockApi.PUT.mockImplementation((_path: string, options: { body: object }) => ok(options.body))
}

beforeEach(() => {
  window.localStorage.clear()
  vi.mocked(push.pushSupport).mockReturnValue('supported')
  vi.stubGlobal('Notification', { permission: 'granted' })
  rememberRemindersOn(true)
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('checkReminders', () => {
  it('has nothing to say when reminders were never turned on here', async () => {
    rememberRemindersOn(false)

    expect(await checkReminders()).toBe('none')
    expect(mockApi.GET).not.toHaveBeenCalled()
  })

  it('is fine when the saved subscription matches the key', async () => {
    server({ saved: true })
    vi.mocked(push.currentSubscription).mockResolvedValue(CURRENT)

    expect(await checkReminders()).toBe('ok')
  })

  it('renews a subscription made with an old key, keeping the settings', async () => {
    server({ saved: true })
    vi.mocked(push.currentSubscription).mockResolvedValue(OLD)
    vi.mocked(push.subscribe).mockResolvedValue(CURRENT)

    expect(await checkReminders()).toBe('renewed')
    expect(OLD.unsubscribe).toHaveBeenCalled()
    expect(push.subscribe).toHaveBeenCalledWith(KEY)
    expect(mockApi.PUT).toHaveBeenCalledWith('/push/subscriptions', {
      body: expect.objectContaining({ endpoint: CURRENT.endpoint, morning_hour: 7 }),
    })
    expect(mockApi.POST).toHaveBeenCalledWith('/push/subscriptions/remove', {
      body: { endpoint: OLD.endpoint },
    })
  })

  it('has stopped when the browser lost its subscription', async () => {
    server({ saved: true })
    vi.mocked(push.currentSubscription).mockResolvedValue(null)

    expect(await checkReminders()).toBe('stopped')
  })

  it('has stopped when the server forgot this browser', async () => {
    server({ saved: false })
    vi.mocked(push.currentSubscription).mockResolvedValue(CURRENT)

    expect(await checkReminders()).toBe('stopped')
  })

  it('has stopped when notifications were blocked since', async () => {
    vi.stubGlobal('Notification', { permission: 'denied' })

    expect(await checkReminders()).toBe('stopped')
  })
})

describe('madeWithKey', () => {
  it('compares the key a subscription was made with', () => {
    expect(madeWithKey(CURRENT, KEY)).toBe(true)
    expect(madeWithKey(OLD, KEY)).toBe(false)
  })

  it('counts an unknown key as a match', () => {
    expect(madeWithKey(browserSubscription('https://x', null), KEY)).toBe(true)
  })
})

it('remembers turning reminders on and off', () => {
  rememberRemindersOn(false)
  expect(remindersWereOn()).toBe(false)

  rememberRemindersOn(true)
  expect(remindersWereOn()).toBe(true)
})
