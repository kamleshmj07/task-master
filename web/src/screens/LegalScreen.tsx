import { type ReactNode, type RefObject, useEffect, useRef } from 'react'

import { CONTACT_EMAIL, type LegalPage, UPDATED } from '@/legal'

/**
 * The privacy policy and the terms of use, at `/#privacy` and `/#terms`.
 *
 * Readable without signing in (sign-up links here, and app stores ask for a
 * public privacy address), so they need no data from the API.
 */

export function LegalScreen({ page, onClose }: { page: LegalPage; onClose: () => void }) {
  const heading = useRef<HTMLHeadingElement>(null)

  // Start at the top with the heading focused, as on a new page.
  useEffect(() => {
    window.scrollTo?.(0, 0)
    heading.current?.focus()
  }, [page])

  return (
    <main className="legal stack">
      <a
        href="/"
        className="legal-back"
        onClick={(event) => {
          event.preventDefault()
          onClose()
        }}
      >
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M15 18l-6-6 6-6" />
        </svg>
        Back to the app
      </a>
      {page === 'privacy' ? <Privacy heading={heading} /> : <Terms heading={heading} />}
      <LegalLinks current={page} />
    </main>
  )
}

/** Privacy · Terms · Contact, for the foot of the sign-in page and the legal pages. */
export function LegalLinks({ current }: { current?: LegalPage }) {
  return (
    <nav aria-label="About" className="legal-links">
      {current !== 'privacy' && <a href="#privacy">Privacy</a>}
      {current !== 'terms' && <a href="#terms">Terms</a>}
      <a href={`mailto:${CONTACT_EMAIL}`}>Contact</a>
    </nav>
  )
}

interface PageProps {
  heading: RefObject<HTMLHeadingElement | null>
}

function Title({ heading, children }: PageProps & { children: ReactNode }) {
  return (
    <>
      <h1 ref={heading} tabIndex={-1}>
        {children}
      </h1>
      <p className="muted small">Last updated {UPDATED}</p>
    </>
  )
}

function Mail() {
  return <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>
}

function Privacy({ heading }: PageProps) {
  return (
    <>
      <Title heading={heading}>Privacy policy</Title>
      <p className="legal-summary">
        In short: we keep only what the app needs to work. No ads, no tracking, and we never sell or share your data.
      </p>

      <h2>Who we are</h2>
      <p>
        Task Master is run by Anti-Procrastinator, a free hobby project from India. Questions or requests: <Mail />.
      </p>

      <h2>What we keep</h2>
      <ul>
        <li>
          <strong>Your account:</strong> email, name, time zone, and your password, stored only as a secure hash.
        </li>
        <li>
          <strong>What you write:</strong> goals, tasks, steps, routines, daily plans, and the reasons you give when
          you postpone.
        </li>
        <li>
          <strong>Reminders, if you turn them on:</strong> the push address your browser gives us and the times you
          choose.
        </li>
        <li>
          <strong>Security records:</strong> failed sign-ins and request counts, to stop password guessing. These
          clear themselves within days.
        </li>
      </ul>

      <h2>Cookies and your device</h2>
      <p>
        Cookies are used only to keep you signed in. No advertising or analytics cookies. The app also remembers a
        few small choices on your device, such as whether you hid today&apos;s tips; they never leave it.
      </p>

      <h2>Who helps run it</h2>
      <p>These services handle data only to run the app:</p>
      <ul>
        <li>
          <strong>Vercel</strong> hosts the app.
        </li>
        <li>
          <strong>Neon</strong> stores the database.
        </li>
        <li>
          <strong>GitHub</strong> keeps encrypted nightly backups for 30 days.
        </li>
        <li>
          <strong>Sentry</strong> receives crash reports, with names, emails and addresses removed.
        </li>
        <li>
          <strong>Apple, Google or Mozilla</strong> deliver reminders to your device, depending on your browser.
        </li>
      </ul>
      <p>Some of these store data outside India.</p>

      <h2>How long we keep it</h2>
      <p>Until you delete your account. After that, it is gone from backups within 30 days.</p>

      <h2>Your rights</h2>
      <p>
        You can see, correct or delete your data at any time. Change your details in Settings, delete your account
        there too, or email <Mail /> and we will reply within 30 days. These rights come from India&apos;s Digital
        Personal Data Protection Act, 2023.
      </p>

      <h2>Children</h2>
      <p>The app is for people aged 18 and over.</p>

      <h2>Changes</h2>
      <p>If this policy changes, the date above changes too. We will tell you in the app about anything important.</p>
    </>
  )
}

function Terms({ heading }: PageProps) {
  return (
    <>
      <Title heading={heading}>Terms of use</Title>
      <p className="legal-summary">In short: a free hobby app, offered as it is. Your tasks stay yours. Please use it fairly.</p>

      <h2>The service</h2>
      <p>
        Task Master is run by Anti-Procrastinator, a free hobby project from India. Using it means you accept these
        terms. You must be 18 or older.
      </p>

      <h2>Your account</h2>
      <p>Keep your password to yourself. One account per person.</p>

      <h2>Your content</h2>
      <p>
        What you write stays yours. We store it only to show it back to you, as the{' '}
        <a href="#privacy">Privacy policy</a> explains.
      </p>

      <h2>Fair use</h2>
      <p>
        Don&apos;t try to break in, overload the app, get into other people&apos;s accounts, or use it for anything
        illegal. We may close accounts that do.
      </p>

      <h2>No guarantees</h2>
      <p>
        The app is offered as it is, without any promise that it will always be available or free of errors.
        Reminders can arrive late or not at all, so don&apos;t rely on them for anything critical. As far as the law
        allows, we are not liable for any loss from using the app.
      </p>

      <h2>Changes and closing</h2>
      <p>
        We may change the app or these terms. If the app is ever closing, we will tell you in the app at least 30
        days before, so you have time to copy what you need.
      </p>

      <h2>Law</h2>
      <p>These terms follow the laws of India, and the courts of India decide any dispute.</p>

      <h2>Contact</h2>
      <p>
        <Mail />
      </p>
    </>
  )
}
