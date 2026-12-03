import { useEffect, useState } from 'react'

import { todayIso } from '@/dates'
import { useNavigation } from '@/navigation'
import { checkReminders, dismissStoppedNote, stoppedNoteDismissed } from '@/reminders'

/**
 * A note on Today when reminders were turned on in this browser but no longer
 * reach it. A subscription made with an old key is renewed quietly instead.
 */
export function RemindersStoppedNote() {
  const { go } = useNavigation()
  const [stopped, setStopped] = useState(false)

  useEffect(() => {
    let cancelled = false
    if (stoppedNoteDismissed(todayIso())) return
    void checkReminders().then((health) => {
      if (!cancelled) setStopped(health === 'stopped')
    })
    return () => {
      cancelled = true
    }
  }, [])

  if (!stopped) return null

  function handleNotNow() {
    dismissStoppedNote(todayIso())
    setStopped(false)
  }

  return (
    <section className="panel reminders-stopped stack-sm" aria-labelledby="reminders-stopped-heading">
      <h2 id="reminders-stopped-heading">Reminders stopped on this phone</h2>
      <p className="muted">They no longer reach this phone. Turn them on again in Settings.</p>
      <div className="row">
        <button type="button" className="primary" onClick={() => go('settings')}>
          Open settings
        </button>
        <button type="button" className="ghost" onClick={handleNotNow}>
          Not now
        </button>
      </div>
    </section>
  )
}
