import * as Sentry from '@sentry/react'
import { describe, expect, it, vi } from 'vitest'

import { bareUrl, redact, scrubEvent, startErrorTracking } from '@/errorTracking'

vi.mock('@sentry/react', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@sentry/react')>()),
  init: vi.fn(),
}))

describe('startErrorTracking', () => {
  it('stays off without a DSN', () => {
    expect(startErrorTracking(undefined)).toBe(false)
    expect(Sentry.init).not.toHaveBeenCalled()
  })

  it('starts without personal data or breadcrumbs', () => {
    expect(startErrorTracking('https://key@o1.ingest.sentry.io/1')).toBe(true)

    const options = vi.mocked(Sentry.init).mock.calls[0]![0]!
    expect(options).toMatchObject({
      dsn: 'https://key@o1.ingest.sentry.io/1',
      tracesSampleRate: 0,
      dataCollection: { userInfo: false, cookies: false, httpHeaders: false, httpBodies: [], urlQueryParams: false },
    })
    const integrations = options.integrations as (defaults: { name: string }[]) => { name: string }[]
    const kept = integrations([{ name: 'Breadcrumbs' }, { name: 'BrowserSession' }, { name: 'GlobalHandlers' }])
    expect(kept.map((integration) => integration.name)).toEqual(['GlobalHandlers'])
  })
})

describe('scrubEvent', () => {
  it('drops the user, breadcrumbs, headers and the address’s query and hash', () => {
    const scrubbed = scrubEvent({
      type: undefined,
      user: { email: 'ada@example.com' },
      breadcrumbs: [{ message: 'click on Plan grocery' }],
      request: {
        url: 'https://app.example/?view=done#reset=secret-token',
        headers: { Referer: 'https://app.example/#reset=secret-token' },
      },
    })

    expect(scrubbed.user).toBeUndefined()
    expect(scrubbed.breadcrumbs).toBeUndefined()
    expect(scrubbed.request).toEqual({ url: 'https://app.example/' })
  })

  it('blanks emails in error messages', () => {
    const scrubbed = scrubEvent({
      type: undefined,
      message: 'Could not load ada@example.com',
      exception: { values: [{ value: 'No account for bob.smith+x@mail.co.uk' }] },
    })

    expect(scrubbed.message).toBe('Could not load [redacted]')
    expect(scrubbed.exception?.values?.[0]?.value).toBe('No account for [redacted]')
  })
})

describe('helpers', () => {
  it('keeps text without emails as it is', () => {
    expect(redact('Network error')).toBe('Network error')
  })

  it('strips the query and hash from an address', () => {
    expect(bareUrl('/tasks?view=done#x')).toBe('/tasks')
    expect(bareUrl('/today')).toBe('/today')
  })
})
