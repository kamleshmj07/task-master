import type { ScreenName } from '@/navigation'

/** Where the service worker lives; it shows reminders (`public/sw.js`). */
export const SERVICE_WORKER_URL = '/sw.js'

/** What this browser can do about reminders, decided before showing any control. */
export type PushSupport =
  | 'supported'
  // An iPhone or iPad in Safari: reminders need the app on the home screen first.
  | 'install-first'
  | 'unsupported'

/** Screens a tapped reminder may open, by the hash it carries (`/#goals`). */
const SCREENS_BY_HASH: Record<string, ScreenName> = {
  '#today': 'today',
  '#tasks': 'tasks',
  '#routines': 'routines',
  '#goals': 'goals',
  '#settings': 'settings',
}

/** The screen a reminder's `/#…` link names, if any. */
export function screenFromHash(hash: string): ScreenName | null {
  return SCREENS_BY_HASH[hash] ?? null
}

/** The screen named by a link such as `/#goals` (from the service worker). */
export function screenFromUrl(url: string): ScreenName | null {
  return screenFromHash(new URL(url, 'https://placeholder.invalid').hash)
}

function isAppleMobile(): boolean {
  // iPadOS reports itself as a Mac, so touch support tells them apart.
  return /iPhone|iPad|iPod/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1)
}

function isInstalled(): boolean {
  const standalone = (navigator as Navigator & { standalone?: boolean }).standalone === true
  return standalone || window.matchMedia('(display-mode: standalone)').matches
}

/** Whether reminders can be turned on in this browser, as it is now. */
export function pushSupport(): PushSupport {
  const capable = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window
  if (isAppleMobile() && !isInstalled()) return 'install-first'
  return capable ? 'supported' : 'unsupported'
}

/** Register the service worker once the page has loaded; failures are harmless. */
export function registerServiceWorker(): void {
  if (!('serviceWorker' in navigator)) return
  window.addEventListener('load', () => {
    navigator.serviceWorker.register(SERVICE_WORKER_URL).catch(() => undefined)
  })
}

/** This browser's current push subscription, if it has one. */
export async function currentSubscription(): Promise<PushSubscription | null> {
  const registration = await navigator.serviceWorker.ready
  return registration.pushManager.getSubscription()
}

/** Ask permission (the browser's own prompt) and subscribe with our public key. */
export async function subscribe(publicKey: string): Promise<PushSubscription> {
  const registration = await navigator.serviceWorker.ready
  return registration.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: base64UrlToBytes(publicKey),
  })
}

/** The endpoint and keys the API stores, from a browser subscription. */
export function subscriptionKeys(subscription: PushSubscription): {
  endpoint: string
  keys: { p256dh: string; auth: string }
} {
  const json = subscription.toJSON()
  return {
    endpoint: subscription.endpoint,
    keys: { p256dh: json.keys?.p256dh ?? '', auth: json.keys?.auth ?? '' },
  }
}

/** Decode base64url (no padding), as VAPID public keys are written. */
export function base64UrlToBytes(value: string): Uint8Array<ArrayBuffer> {
  const base64 = value.replace(/-/g, '+').replace(/_/g, '/')
  const padded = base64 + '='.repeat((4 - (base64.length % 4)) % 4)
  const binary = atob(padded)
  const bytes = new Uint8Array(new ArrayBuffer(binary.length))
  for (let index = 0; index < binary.length; index++) bytes[index] = binary.charCodeAt(index)
  return bytes
}

/** "08:00" for 8: reminders go out on the hour. */
export function hourLabel(hour: number): string {
  return `${String(hour).padStart(2, '0')}:00`
}
