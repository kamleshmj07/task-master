import type { PushSubscriptionRead, ReminderSettings } from '@task-master/api-client'
import { useEffect, useState } from 'react'

import { api, errorMessage } from '@/api'
import { currentSubscription, hourLabel, pushSupport, subscribe, subscriptionKeys } from '@/push'
import { madeWithKey, rememberRemindersOn, remindersWereOn, renewSubscription } from '@/reminders'

const HOURS = Array.from({ length: 24 }, (_, hour) => hour)

const DEFAULTS: ReminderSettings = {
  morning_enabled: true,
  morning_hour: 8,
  evening_enabled: true,
  evening_hour: 19,
  alerts_enabled: true,
}

type State =
  | { kind: 'loading' }
  | { kind: 'install-first' }
  | { kind: 'unsupported' }
  | { kind: 'not-set-up' }
  | { kind: 'blocked' }
  | { kind: 'off'; publicKey: string }
  | { kind: 'on'; publicKey: string; subscription: PushSubscription; settings: ReminderSettings }

/** Phone reminders for this browser: turn them on, pick hours, test, turn off. */
export function RemindersCard() {
  const [state, setState] = useState<State>({ kind: 'loading' })
  const [message, setMessage] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let cancelled = false
    void loadState().then((next) => {
      if (cancelled) return
      setState(next)
      // Turned on here before, yet not subscribed now: say why the button is back.
      if (next.kind === 'off' && remindersWereOn()) {
        setMessage('Reminders stopped on this phone. Turn them on again to keep getting them.')
      }
    })
    return () => {
      cancelled = true
    }
  }, [])

  async function save(subscription: PushSubscription, settings: ReminderSettings, publicKey: string) {
    const { data, error } = await api.PUT('/push/subscriptions', {
      body: { ...subscriptionKeys(subscription), ...settings },
    })
    if (error || !data) {
      setMessage(errorMessage(error))
      return
    }
    rememberRemindersOn(true)
    setState({ kind: 'on', publicKey, subscription, settings: pickSettings(data) })
  }

  async function handleTurnOn(publicKey: string) {
    setBusy(true)
    setMessage(null)
    try {
      const subscription = (await currentSubscription()) ?? (await subscribe(publicKey))
      await save(subscription, DEFAULTS, publicKey)
    } catch {
      // Refused at the browser's prompt, or the push service was unreachable.
      setState(Notification.permission === 'denied' ? { kind: 'blocked' } : { kind: 'off', publicKey })
      if (Notification.permission !== 'denied') setMessage("Reminders couldn't be turned on. Please try again.")
    } finally {
      setBusy(false)
    }
  }

  async function handleChange(changes: Partial<ReminderSettings>) {
    if (state.kind !== 'on') return
    setMessage(null)
    await save(state.subscription, { ...state.settings, ...changes }, state.publicKey)
  }

  async function handleTest() {
    if (state.kind !== 'on') return
    setMessage(null)
    const { error } = await api.POST('/push/test', { body: { endpoint: state.subscription.endpoint } })
    setMessage(error ? errorMessage(error) : 'Test reminder sent. It should arrive in a moment.')
  }

  async function handleTurnOff() {
    if (state.kind !== 'on') return
    setBusy(true)
    await api.POST('/push/subscriptions/remove', { body: { endpoint: state.subscription.endpoint } })
    await state.subscription.unsubscribe().catch(() => false)
    rememberRemindersOn(false)
    setState({ kind: 'off', publicKey: state.publicKey })
    setMessage('Reminders are off on this phone.')
    setBusy(false)
  }

  return (
    <section className="card stack" aria-labelledby="reminders-heading">
      <div className="stack-xs">
        <h2 id="reminders-heading">Reminders</h2>
        <p className="muted">On this phone. Nothing is sent when there is nothing to do.</p>
      </div>
      {state.kind === 'loading' && <p className="muted">Checking this browser…</p>}
      {state.kind === 'install-first' && <InstallFirst />}
      {state.kind === 'unsupported' && <p>This browser can’t show reminders. Try Chrome, Edge, Firefox or Safari.</p>}
      {state.kind === 'not-set-up' && <p>Reminders aren’t available yet. They are still being set up.</p>}
      {state.kind === 'blocked' && (
        <p>
          Notifications are blocked for Task Master. Allow them in your phone’s or browser’s settings, then come
          back here.
        </p>
      )}
      {state.kind === 'off' && (
        <div>
          <button
            type="button"
            className="primary"
            disabled={busy}
            onClick={() => void handleTurnOn(state.publicKey)}
          >
            Turn on reminders
          </button>
        </div>
      )}
      {state.kind === 'on' && (
        <ReminderControls
          settings={state.settings}
          busy={busy}
          onChange={(changes) => void handleChange(changes)}
          onTest={() => void handleTest()}
          onTurnOff={() => void handleTurnOff()}
        />
      )}
      {message && <p role="status">{message}</p>}
    </section>
  )
}

async function loadState(): Promise<State> {
  const support = pushSupport()
  if (support !== 'supported') return { kind: support }
  const { data: config } = await api.GET('/push/config')
  if (!config?.available || !config.public_key) return { kind: 'not-set-up' }
  if (Notification.permission === 'denied') return { kind: 'blocked' }
  const publicKey = config.public_key
  const subscription = await currentSubscription()
  if (!subscription) return { kind: 'off', publicKey }
  if (!madeWithKey(subscription, publicKey)) {
    // The server's key changed: subscribe again with it, keeping the settings.
    const renewed = await renewSubscription(subscription, publicKey).catch(() => null)
    const fresh = renewed ? await currentSubscription() : null
    return renewed && fresh
      ? { kind: 'on', publicKey, subscription: fresh, settings: pickSettings(renewed) }
      : { kind: 'off', publicKey }
  }
  const { data } = await api.POST('/push/subscriptions/lookup', { body: { endpoint: subscription.endpoint } })
  // Subscribed in this browser but not saved for this account: offer to turn on.
  if (!data) return { kind: 'off', publicKey }
  return { kind: 'on', publicKey, subscription, settings: pickSettings(data) }
}

function pickSettings(data: PushSubscriptionRead): ReminderSettings {
  return {
    morning_enabled: data.morning_enabled ?? DEFAULTS.morning_enabled,
    morning_hour: data.morning_hour ?? DEFAULTS.morning_hour,
    evening_enabled: data.evening_enabled ?? DEFAULTS.evening_enabled,
    evening_hour: data.evening_hour ?? DEFAULTS.evening_hour,
    alerts_enabled: data.alerts_enabled ?? DEFAULTS.alerts_enabled,
  }
}

function InstallFirst() {
  return (
    <div className="stack-sm">
      <p>On an iPhone, reminders work once Task Master is on your home screen.</p>
      <ol className="install-steps">
        <li>
          Tap <strong>Share</strong> at the bottom of Safari.
        </li>
        <li>
          Choose <strong>Add to Home Screen</strong>.
        </li>
        <li>Open Task Master from the new icon and come back here.</li>
      </ol>
    </div>
  )
}

interface ControlsProps {
  settings: ReminderSettings
  busy: boolean
  onChange: (changes: Partial<ReminderSettings>) => void
  onTest: () => void
  onTurnOff: () => void
}

function ReminderControls({ settings, busy, onChange, onTest, onTurnOff }: ControlsProps) {
  return (
    <div className="stack">
      <ReminderRow
        id="morning"
        label="Morning: your three for today"
        enabled={settings.morning_enabled}
        hour={settings.morning_hour}
        onToggle={(morning_enabled) => onChange({ morning_enabled })}
        onHour={(morning_hour) => onChange({ morning_hour })}
      />
      <ReminderRow
        id="evening"
        label="Evening: routines still open"
        enabled={settings.evening_enabled}
        hour={settings.evening_hour}
        onToggle={(evening_enabled) => onChange({ evening_enabled })}
        onHour={(evening_hour) => onChange({ evening_hour })}
      />
      <label className="choice reminder-alerts">
        <input
          type="checkbox"
          checked={settings.alerts_enabled}
          onChange={(event) => onChange({ alerts_enabled: event.target.checked })}
        />
        <span className="stack-xs">
          <span className="strong">Alerts from the bell</span>
          <span className="muted small">Deadlines, quiet goals, tasks due soon. Sent with the morning reminder.</span>
        </span>
      </label>
      <div className="row">
        <button type="button" disabled={busy} onClick={onTest}>
          Send a test reminder
        </button>
        <button type="button" className="link" disabled={busy} onClick={onTurnOff}>
          Turn off reminders on this phone
        </button>
      </div>
    </div>
  )
}

interface RowProps {
  id: string
  label: string
  enabled: boolean
  hour: number
  onToggle: (enabled: boolean) => void
  onHour: (hour: number) => void
}

function ReminderRow({ id, label, enabled, hour, onToggle, onHour }: RowProps) {
  return (
    <div className="reminder-row">
      <label className="choice">
        <input type="checkbox" checked={enabled} onChange={(event) => onToggle(event.target.checked)} />
        <span className="strong">{label}</span>
      </label>
      <label className="reminder-hour" htmlFor={`${id}-hour`}>
        At
        <select
          id={`${id}-hour`}
          value={hour}
          disabled={!enabled}
          onChange={(event) => onHour(Number(event.target.value))}
        >
          {HOURS.map((value) => (
            <option key={value} value={value}>
              {hourLabel(value)}
            </option>
          ))}
        </select>
      </label>
    </div>
  )
}
