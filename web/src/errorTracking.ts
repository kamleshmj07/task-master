import * as Sentry from '@sentry/react'

/**
 * Error tracking with Sentry: crashes in the browser reach a dashboard.
 *
 * Off unless the build sets `VITE_SENTRY_DSN`. Nothing personal is sent: no
 * user, no breadcrumbs (they would record clicks on buttons named after
 * tasks), no sessions, and addresses lose their query and `#…` part (a reset
 * link's token lives there). Email addresses are blanked from messages.
 */

const EMAIL = /[\w.+-]+@[\w-]+(\.[\w-]+)+/g
const REDACTED = '[redacted]'
// Integrations left out: they record what people click and type, or count sessions.
const LEFT_OUT = new Set(['Breadcrumbs', 'BrowserSession'])

/** `text` with every email address blanked. */
export function redact(text: string): string {
  return text.replace(EMAIL, REDACTED)
}

/** An address without its query string and hash. */
export function bareUrl(url: string): string {
  return url.split(/[?#]/, 1)[0] ?? ''
}

/** Strip anything that could identify a person from an error report. */
export function scrubEvent(event: Sentry.ErrorEvent): Sentry.ErrorEvent {
  delete event.user
  delete event.breadcrumbs
  if (event.request) {
    event.request = event.request.url ? { url: bareUrl(event.request.url) } : {}
  }
  for (const exception of event.exception?.values ?? []) {
    if (exception.value) exception.value = redact(exception.value)
  }
  if (event.message) event.message = redact(event.message)
  return event
}

/** Start Sentry when the build has a DSN; returns whether it started. */
export function startErrorTracking(
  dsn: string | undefined = import.meta.env.VITE_SENTRY_DSN as string | undefined,
): boolean {
  if (!dsn) return false
  Sentry.init({
    dsn,
    environment: import.meta.env.MODE,
    // Collect no user details, cookies, headers, bodies or query parameters.
    dataCollection: { userInfo: false, cookies: false, httpHeaders: false, httpBodies: [], urlQueryParams: false },
    tracesSampleRate: 0,
    integrations: (defaults) => defaults.filter((integration) => !LEFT_OUT.has(integration.name)),
    beforeSend: scrubEvent,
  })
  return true
}
