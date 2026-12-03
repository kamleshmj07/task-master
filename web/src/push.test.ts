import { afterEach, describe, expect, it, vi } from 'vitest'

import { base64UrlToBytes, hourLabel, pushSupport, screenFromHash, screenFromUrl } from '@/push'

const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148'
const DESKTOP = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/140.0 Safari/537.36'

function browser({ userAgent, standalone = false, push = true }: { userAgent: string; standalone?: boolean; push?: boolean }) {
  vi.spyOn(navigator, 'userAgent', 'get').mockReturnValue(userAgent)
  vi.stubGlobal('matchMedia', () => ({ matches: standalone }))
  if (push) {
    vi.stubGlobal('PushManager', class {})
    vi.stubGlobal('Notification', { permission: 'default' })
    Object.defineProperty(navigator, 'serviceWorker', { value: {}, configurable: true })
  }
}

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  Reflect.deleteProperty(navigator, 'serviceWorker')
})

describe('pushSupport', () => {
  it('asks an iPhone in Safari to install first', () => {
    browser({ userAgent: IPHONE })

    expect(pushSupport()).toBe('install-first')
  })

  it('is supported on an iPhone once opened from the home screen', () => {
    browser({ userAgent: IPHONE, standalone: true })

    expect(pushSupport()).toBe('supported')
  })

  it('is supported in a desktop browser with push', () => {
    browser({ userAgent: DESKTOP })

    expect(pushSupport()).toBe('supported')
  })

  it('is unsupported without the push APIs', () => {
    browser({ userAgent: DESKTOP, push: false })

    expect(pushSupport()).toBe('unsupported')
  })
})

describe('reminder links', () => {
  it.each([
    ['#goals', 'goals'],
    ['#tasks', 'tasks'],
    ['#today', 'today'],
  ])('opens %s', (hash, screen) => {
    expect(screenFromHash(hash)).toBe(screen)
  })

  it('ignores other hashes, such as a reset link', () => {
    expect(screenFromHash('#reset=token')).toBeNull()
  })

  it('reads the screen from a full link', () => {
    expect(screenFromUrl('/#routines')).toBe('routines')
    expect(screenFromUrl('/')).toBeNull()
  })
})

describe('helpers', () => {
  it('decodes a base64url key without padding', () => {
    expect(Array.from(base64UrlToBytes('AQID_-8'))).toEqual([1, 2, 3, 255, 239])
  })

  it('writes hours on the hour', () => {
    expect(hourLabel(8)).toBe('08:00')
    expect(hourLabel(19)).toBe('19:00')
  })
})
