/** The legal pages' addresses and shared details (see `screens/LegalScreen.tsx`). */

export type LegalPage = 'privacy' | 'terms'

/** Shown on both pages for privacy questions and requests. */
export const CONTACT_EMAIL = 'kamleshmj07@gmail.com'
/** When either page last changed in substance. */
export const UPDATED = '3 December 2026'

const PAGES_BY_HASH: Record<string, LegalPage> = { '#privacy': 'privacy', '#terms': 'terms' }

/** The legal page a `#privacy` or `#terms` address names, if any. */
export function legalPageFromHash(hash: string): LegalPage | null {
  return PAGES_BY_HASH[hash] ?? null
}
