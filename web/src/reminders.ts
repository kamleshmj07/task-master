import type { PushSubscriptionRead } from '@task-master/api-client'

import { api } from '@/api'
import { base64UrlToBytes, currentSubscription, pushSupport, subscribe, subscriptionKeys } from '@/push'

/** Set while reminders are meant to be on in this browser (per-browser memory). */
const ON_KEY = 'task-master:reminders-on'
/** The day the "reminders stopped" note on Today was put away. */
const DISMISSED_KEY = 'task-master:reminders-stopped-dismissed'

/**
 * How this browser's reminders are doing, checked when the app opens:
 * - `none`: they were never turned on here, or cannot be (nothing to say)
 * - `ok`: subscribed and saved for this account
 * - `renewed`: the server's key had changed; quietly subscribed again
 * - `stopped`: they were on, but no longer reach this browser
 */
export type ReminderHealth = 'none' | 'ok' | 'renewed' | 'stopped'

function readFlag(key: string): string | null {
  try {
    return window.localStorage.getItem(key)
  } catch {
    return null
  }
}

function writeFlag(key: string, value: string | null): void {
  try {
    if (value === null) window.localStorage.removeItem(key)
    else window.localStorage.setItem(key, value)
  } catch {
    // Private mode or blocked storage: the note may just show again.
  }
}

/** Remember that reminders were turned on (or off) in this browser. */
export function rememberRemindersOn(on: boolean): void {
  writeFlag(ON_KEY, on ? '1' : null)
  if (on) writeFlag(DISMISSED_KEY, null)
}

/** Whether reminders were turned on in this browser and not turned off since. */
export function remindersWereOn(): boolean {
  return readFlag(ON_KEY) === '1'
}

/** Put the "reminders stopped" note away for `day` (YYYY-MM-DD). */
export function dismissStoppedNote(day: string): void {
  writeFlag(DISMISSED_KEY, day)
}

/** Whether the note was put away on `day`. */
export function stoppedNoteDismissed(day: string): boolean {
  return readFlag(DISMISSED_KEY) === day
}

/** Whether `subscription` was made with `publicKey` (unknown counts as a match). */
export function madeWithKey(subscription: PushSubscription, publicKey: string): boolean {
  const used = subscription.options.applicationServerKey
  if (!used) return true
  const expected = base64UrlToBytes(publicKey)
  const actual = new Uint8Array(used)
  return actual.length === expected.length && actual.every((byte, index) => byte === expected[index])
}

/**
 * Subscribe again with the server's current key, keeping the old settings,
 * and forget the old subscription. Needs no prompt: permission stays granted.
 */
export async function renewSubscription(old: PushSubscription, publicKey: string): Promise<PushSubscriptionRead | null> {
  const { data: saved } = await api.POST('/push/subscriptions/lookup', { body: { endpoint: old.endpoint } })
  await old.unsubscribe().catch(() => false)
  const fresh = await subscribe(publicKey)
  // The fresh endpoint and keys replace the old ones; the settings carry over.
  const { data } = await api.PUT('/push/subscriptions', {
    body: { ...saved, ...subscriptionKeys(fresh) },
  })
  if (old.endpoint !== fresh.endpoint) {
    await api.POST('/push/subscriptions/remove', { body: { endpoint: old.endpoint } })
  }
  return data ?? null
}

/** Check this browser's reminders, renewing a subscription made with an old key. */
export async function checkReminders(): Promise<ReminderHealth> {
  if (!remindersWereOn() || pushSupport() !== 'supported') return 'none'
  if (Notification.permission !== 'granted') return 'stopped'
  const { data: config } = await api.GET('/push/config')
  if (!config?.available || !config.public_key) return 'none'
  try {
    const subscription = await currentSubscription()
    if (!subscription) return 'stopped'
    if (!madeWithKey(subscription, config.public_key)) {
      return (await renewSubscription(subscription, config.public_key)) ? 'renewed' : 'stopped'
    }
    const { data } = await api.POST('/push/subscriptions/lookup', { body: { endpoint: subscription.endpoint } })
    return data ? 'ok' : 'stopped'
  } catch {
    return 'stopped'
  }
}
